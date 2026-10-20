# Development entry point

Read [README](README.md), [CONTRIBUTING](CONTRIBUTING.md), [architecture](docs/ARCHITECTURE.md), [setup](docs/SETUP.md), [deployment and restore](docs/DEPLOYMENT.md), and [workflow](docs/WORKFLOW.md) before changes. These general documents are the source of truth for every AI tool and human contributor.

Preserve existing history and uncommitted work. Use an isolated feature, fix, or ai-test branch; obtain task-specific approval before committing or pushing, then use a pull request. Never force push, expose secrets, deploy production, or alter live data without explicit authorization. Report actual validation and unresolved failures.

跨工具交接入口：[docs/AI-HANDOFF.md](docs/AI-HANDOFF.md)。重大修改後依通用模板保存可跨工具閱讀的紀錄；本輪commit/push/PR尚待擁有者確認。
