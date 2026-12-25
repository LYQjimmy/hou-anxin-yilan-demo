"""One shared point-in-time feature contract for training and later inference."""
from datetime import timedelta
import statistics

from ..features import FEATURE_NAMES as ORIGINAL_FEATURES, snapshot_from_state
from ..replay import effective_queue, replay, ordered_events
from ..schemas import aware, parse_time

EXTRA_FEATURES = (
    'service_mean_3', 'service_mean_5', 'service_mean_10', 'service_std_10',
    'completed_last_30', 'service_mean_minus_history', 'completed_today',
    'ahead_returned', 'ahead_priority', 'checkins_per_minute_30', 'calls_per_minute_30',
    'minutes_since_pause', 'pauses_last_30', 'minutes_since_priority', 'returns_last_30',
    'data_age_minutes', 'minutes_to_scheduled_start', 'minutes_since_scheduled_start',
    'session_opened', 'occupied_rooms', 'known_pause_elapsed_minutes', 'known_open_delay_remaining',
)
FEATURE_NAMES = ORIGINAL_FEATURES + EXTRA_FEATURES
CATEGORICAL = ('session_period', 'department', 'doctor_id')
SIGNED = {'service_mean_minus_history'}
SERVICE_FEATURES = ('historical_service_mean_minutes', 'session_period', 'department', 'doctor_id',
                    'service_mean_3', 'service_mean_5', 'service_mean_10', 'service_std_10',
                    'completed_last_30', 'service_mean_minus_history', 'completed_today')


def from_received_state(state, received, encounter_id, as_of):
    """Caller supplies only a contiguous, already-received prefix; reject violations."""
    as_of = aware(as_of)
    if len(received) != state['last_sequence'] or not received:
        raise ValueError('State/prefix mismatch')
    if any(e.event_sequence != i or parse_time(e.recorded_at) > as_of or parse_time(e.occurred_at) > as_of
           for i, e in enumerate(received, 1)):
        raise ValueError('Only a received contiguous prefix is allowed')
    base = snapshot_from_state(state, encounter_id, as_of)['features']
    doctors = {r['doctor_id'] for r in state['rooms'].values()}
    completions = [c for c in state['completions'] if c['doctor_id'] in doctors]
    durations = [c['active_service_minutes'] for c in completions]
    cutoff = as_of - timedelta(minutes=30)
    recent_events = [e for e in received if parse_time(e.occurred_at) >= cutoff]
    queue = effective_queue(state)
    index = next((i for i, p in enumerate(queue) if p['encounter_id'] == encounter_id), 0)
    ahead = queue[:index]
    def ago(kind):
        matching = [e for e in received if e.event_type == kind]
        return (as_of - parse_time(matching[-1].occurred_at)).total_seconds()/60 if matching else None
    def mean(n):
        return statistics.mean(durations[-n:]) if durations else None
    scheduled = parse_time(state['session']['scheduled_start'])
    elapsed = (as_of - scheduled).total_seconds()/60
    pause_age = ago('DOCTOR_PAUSED')
    extra = (
        mean(3), mean(5), mean(10), statistics.pstdev(durations[-10:]) if durations else None,
        sum(parse_time(c['completed_at']) >= cutoff for c in completions),
        mean(5) - base['historical_service_mean_minutes'] if durations else None, len(completions),
        sum(p['episode'] > 1 for p in ahead), sum(p['priority'] > 0 for p in ahead),
        sum(e.event_type in {'CHECKED_IN', 'RECHECKED_IN'} for e in recent_events)/30,
        sum(e.event_type == 'CALLED' for e in recent_events)/30,
        pause_age, sum(e.event_type == 'DOCTOR_PAUSED' for e in recent_events), ago('PRIORITY_INSERTED'),
        sum(e.event_type == 'RECHECKED_IN' for e in recent_events),
        (as_of - max(parse_time(e.occurred_at) for e in received)).total_seconds()/60,
        max(0., -elapsed), max(0., elapsed), bool(state['session']['opened']),
        sum(r['encounter_id'] is not None for r in state['rooms'].values()),
        pause_age if base['known_paused'] and pause_age is not None else 0.,
        max(0., base['known_delay_minutes'] - max(0., elapsed)) if not state['session']['opened'] else 0.,
    )
    return {**base, **dict(zip(EXTRA_FEATURES, extra))}


def snapshot(events, encounter_id, as_of):
    state = replay(events, as_of=as_of, knowledge=True)
    prefix = ordered_events(events)[:state['last_sequence']]
    return from_received_state(state, prefix, encounter_id, as_of)


def known_queue_wait(features, service_minutes):
    """Single-room known queue rollout, no future arrivals, skips or sampled jobs.

    All waiting patients share the observable doctor-level expected service time.
    Residual=max(0,mean-elapsed); unannounced pause duration cannot be inferred.
    This is a separate hybrid-v1 assumption, never the frozen historical rule.
    """
    mu = max(1/60, float(service_minutes))
    residual = max(0., mu - features['current_service_elapsed_minutes']) if features['occupied_rooms'] else 0.
    opening = (features['minutes_to_scheduled_start'] + features['known_open_delay_remaining']) if not features['session_opened'] else 0.
    # No invented pause length: only an explicit known delay can be added.
    announced = features['known_delay_minutes'] if features['known_paused'] and features['session_opened'] else 0.
    return max(0., opening + announced + residual + features['effective_ahead'] * mu)
