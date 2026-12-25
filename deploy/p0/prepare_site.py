"""Stage only the current frontend and bounded API gateway in the Sites checkout."""
from pathlib import Path
import shutil
ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "outputs/p0-sites-20261130/site/.sites-checkout"
if not (SITE / ".git").exists():
    raise SystemExit("Open the existing Site source with the official helper first")
for folder in ("app", "components", "lib", "hooks", "tests", "staging"):
    shutil.copytree(ROOT / folder, SITE / folder, dirs_exist_ok=True)
for name in (".gitignore", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "tsconfig.json", "tsconfig.phase3.json", "vite.config.ts", "vite.staging.config.ts"):
    shutil.copyfile(ROOT / name, SITE / name)
shutil.copyfile(ROOT / "deploy/p0/public-gateway.ts", SITE / "lib/public-demo-gateway.ts")
route = SITE / "app/api/[...path]/route.ts"
route.parent.mkdir(parents=True, exist_ok=True)
route.write_text('''import { env } from 'cloudflare:workers';
import { handleGateway, type GatewayConfig } from '@/lib/public-demo-gateway';
export const dynamic = 'force-dynamic';
export function GET(request: Request) { return handleGateway(request, env as unknown as GatewayConfig); }
export function POST(request: Request) { return handleGateway(request, env as unknown as GatewayConfig); }
''', encoding="utf-8")
(SITE / "lib/cloudflare-runtime.d.ts").write_text("declare module 'cloudflare:workers' { export const env: Record<string, unknown>; }\n", encoding="utf-8")
config = (SITE / "vite.config.ts").read_text(encoding="utf-8")
needle = "    css: { postcss: { plugins: [tailwindcss()] } },"
assert config.count(needle) == 1
config = config.replace(needle, "    define: { __HOUANXIN_API_BASE__: JSON.stringify('/api'), __HOUANXIN_PUBLIC_REVIEWER__: 'true' },\n" + needle)
(SITE / "vite.config.ts").write_text(config, encoding="utf-8")
layout = SITE / "app/layout.tsx"
text = layout.read_text(encoding="utf-8").replace('不是只看叫到幾號，而是知道還要等多久。', '選擇宜蘭院所與科別，查看即時候診預估與叫號時間。')
layout.write_text(text, encoding="utf-8")
print("Sites frontend and bounded gateway staged; no secrets, model weights or research data copied.")
