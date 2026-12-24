import { cardClass } from "../../lib/ui";

export default function BackupDisabledNotice() {
  return (
    <div className={`${cardClass} px-6 py-5`}>
      <h2 className="text-[16px] font-semibold tracking-tight text-zinc-50">
        S3 backups are not configured
      </h2>
      <p className="mt-2 text-[14px] leading-relaxed text-zinc-400">
        Backups are disabled because S3 is not configured in{" "}
        <code className="font-mono text-zinc-200">.env</code>. Set{" "}
        <code className="font-mono text-zinc-200">S3_BUCKET</code>,{" "}
        <code className="font-mono text-zinc-200">S3_REGION</code>,{" "}
        <code className="font-mono text-zinc-200">S3_ACCESS_KEY_ID</code> and{" "}
        <code className="font-mono text-zinc-200">S3_SECRET_ACCESS_KEY</code>,
        then restart the app.
      </p>
    </div>
  );
}
