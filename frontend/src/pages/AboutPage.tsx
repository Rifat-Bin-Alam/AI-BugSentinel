import { Activity, ExternalLink, Github, ShieldAlert } from 'lucide-react'
import { Badge } from '../components/ui'

export function AboutPage() {
  const stack = [
    { group: 'Frontend', items: 'React, TypeScript, Vite, Tailwind CSS, Framer Motion, Recharts, Lucide' },
    { group: 'Backend API', items: 'Python 3.13, FastAPI, Uvicorn, Pydantic v2, SQLite' },
    { group: 'ML Engine', items: 'scikit-learn (random_forest_v2 · v2.0-20261222_070543 · 255 features), Isolation Forest baseline, pandas, NumPy, SciPy' },
    { group: 'Dataset', items: 'LogHub HDFS_v1 (11.17M raw lines · 575,061 blocks · 38.7h trace · 71,883 stride-8 benchmark blocks)' },
  ]

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="glass-panel p-7">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-500 to-violet-600 shadow-lg shadow-blue-900/40">
            <Activity className="h-7 w-7 text-white" strokeWidth={2.4} />
          </div>
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-2xl font-extrabold tracking-tight text-white">BugSentinel AI</h2>
              <Badge tone="blue">v1.0.0 Web</Badge>
            </div>
            <p className="text-sm font-medium text-blue-300">
              AI-powered debugging intelligence for developers.
            </p>
          </div>
        </div>
        <p className="mt-5 text-sm leading-relaxed text-slate-300">
          An AI-powered software log anomaly detection platform featuring machine learning,
          chronological temporal validation, concept drift analysis, and evidence-grounded
          explainable detection — running locally through a FastAPI backend and modern React web
          dashboard.
        </p>
      </div>

      <div className="glass-panel space-y-3 p-6">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Developer</h3>
        <div className="text-xl font-bold text-white">Rifat Bin Alam</div>
        <div className="flex flex-wrap gap-3 pt-1">
          <a
            href="https://rifat-bin-alam.vercel.app/"
            target="_blank"
            rel="noreferrer"
            className="btn-primary"
          >
            <ExternalLink className="h-4 w-4" />
            Portfolio
          </a>
          <a
            href="https://github.com/Rifat-Bin-Alam/AI-BugSentinel"
            target="_blank"
            rel="noreferrer"
            className="btn-secondary"
          >
            <Github className="h-4 w-4" />
            GitHub Repository
          </a>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {stack.map((s) => (
          <div key={s.group} className="glass-panel p-5">
            <div className="text-xs font-semibold uppercase tracking-wider text-blue-300">
              {s.group}
            </div>
            <div className="mt-1.5 text-sm text-slate-200">{s.items}</div>
          </div>
        ))}
      </div>

      <div className="glass-panel border-amber-400/20 bg-amber-500/5 p-5">
        <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-amber-200">
          <ShieldAlert className="h-4 w-4" />
          <span>Honest Limitations</span>
        </div>
        <ul className="space-y-1.5 text-xs leading-relaxed text-slate-300">
          <li>
            • Production Random Forest v2 was trained and validated specifically on LogHub HDFS_v1;
            unrelated log formats require retraining on domain-specific data.
          </li>
          <li>
            • Official HDFS_v1 labels originate from handcrafted rules, so real-world noisy logs
            will not necessarily match benchmark scores.
          </li>
          <li>
            • Anomaly scores are uncalibrated ranking signals, not calibrated failure probabilities.
          </li>
          <li>
            • All log parsing, ML inference, and scan history storage remain 100% local on
            localhost — no external cloud services or paid API keys are required.
          </li>
        </ul>
      </div>
    </div>
  )
}
