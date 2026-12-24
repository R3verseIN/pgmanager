import { CheckCircle2, Copy, TriangleAlert } from "lucide-react";

import { messageOf } from "../../lib/errors";
import type { AccountCredentials } from "../../lib/account";
import { copyText } from "../../lib/clipboard";
import {
  buildConnectionString,
  connectionEndpoints,
} from "../../lib/connection";
import { btnPrimary, btnSecondary, cardClass } from "../../lib/ui";
import { useToast } from "../ui/Toast";

interface CredentialsPanelProps {
  credentials: AccountCredentials;
  onDone: () => void;
}

export default function CredentialsPanel({
  credentials,
  onDone,
}: CredentialsPanelProps) {
  const toast = useToast();
  const endpoints = connectionEndpoints();

  async function copy(value: string, label: string) {
    try {
      await copyText(value);
      toast.success(`${label} copied.`);
    } catch (cause) {
      toast.error(`Could not copy ${label.toLowerCase()}: ${messageOf(cause)}`);
    }
  }

  return (
    <div>
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-emerald-400/10 text-emerald-400">
          <CheckCircle2 size={18} aria-hidden="true" />
        </span>
        <div>
          <p className="text-[16px] font-medium text-zinc-100">
            Account ready
          </p>
          <p className="mt-0.5 text-[15px] leading-relaxed text-zinc-400">
            Copy these details now. The password cannot be shown again after
            you close this panel.
          </p>
        </div>
      </div>

      <div className={`${cardClass} mt-5 divide-y divide-white/[0.06] overflow-hidden`}>
        {[
          { label: "Username", value: credentials.username },
          { label: "Database", value: credentials.database },
          { label: "Password", value: credentials.password },
        ].map((item) => (
          <div key={item.label} className="flex items-center gap-3 px-4 py-3">
            <div className="min-w-0 flex-1">
              <p className="text-[11px] font-medium tracking-wide text-zinc-500 uppercase">
                {item.label}
              </p>
              <p className="mt-1 font-mono text-[15px] break-all text-zinc-100">
                {item.value}
              </p>
            </div>
            <button
              type="button"
              className={btnSecondary}
              aria-label={`Copy ${item.label.toLowerCase()}`}
              onClick={() => void copy(item.value, item.label)}
            >
              <Copy size={14} aria-hidden="true" />
              <span className="hidden sm:inline">Copy</span>
            </button>
          </div>
        ))}
      </div>

      <div className="mt-5">
        <p className="mb-2 text-[15px] font-medium text-zinc-300">
          Connection strings
        </p>
        <p className="mb-3 text-[13px] leading-relaxed text-zinc-500">
          One for each enabled access path. Use whichever reaches you.
        </p>
        <div className="space-y-3">
          {endpoints.map((endpoint) => {
            const value = buildConnectionString(credentials, endpoint);
            return (
              <div key={endpoint.label}>
                <div className="mb-1.5 flex items-center justify-between gap-3">
                  <span className="text-[13px] font-medium text-zinc-400">
                    {endpoint.label}
                  </span>
                  <button
                    type="button"
                    className={btnSecondary}
                    onClick={() =>
                      void copy(value, `${endpoint.label} connection string`)
                    }
                  >
                    <Copy size={14} aria-hidden="true" />
                    Copy
                  </button>
                </div>
                <code className="block rounded-lg border border-white/10 bg-black/30 px-3 py-2.5 font-mono text-[14px] leading-relaxed break-all text-zinc-200">
                  {value}
                </code>
              </div>
            );
          })}
        </div>
      </div>

      <div className="mt-5 flex items-start gap-2.5 rounded-lg border border-amber-400/20 bg-amber-400/[0.06] px-3.5 py-3 text-[14px] leading-relaxed text-amber-200">
        <TriangleAlert size={15} aria-hidden="true" className="mt-0.5 shrink-0" />
        <span>
          Store the password somewhere safe. If you lose it, use Reset password
          on this account to create a new one.
        </span>
      </div>

      <div className="mt-6">
        <button type="button" className={`${btnPrimary} w-full`} onClick={onDone}>
          Done
        </button>
      </div>
    </div>
  );
}
