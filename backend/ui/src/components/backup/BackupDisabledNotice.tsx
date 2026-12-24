import { cardClass } from "../../lib/ui";

import InlineCode from "../ui/InlineCode";
export default function BackupDisabledNotice() {
  return (
    <div className={`${cardClass} px-6 py-5`}>
      <h2 className="text-[16px] font-semibold tracking-tight text-zinc-50">
        S3 backups are not configured
      </h2>
      <p className="mt-2 text-[14px] leading-relaxed text-zinc-400">
        Backups are disabled because S3 is not configured in{" "}
        <InlineCode>.env</InlineCode>. Set{" "}
        <InlineCode>S3_BUCKET</InlineCode>,{" "}
        <InlineCode>S3_REGION</InlineCode>,{" "}
        <InlineCode>S3_ACCESS_KEY_ID</InlineCode> and{" "}
        <InlineCode>S3_SECRET_ACCESS_KEY</InlineCode>,
        then restart the app.
      </p>
    </div>
  );
}
