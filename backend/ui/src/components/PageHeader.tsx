import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  actions?: ReactNode;
}

export default function PageHeader({ title, actions }: PageHeaderProps) {
  return (
    <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
      <h1 className="text-[26px] leading-tight font-semibold tracking-tight text-zinc-50">
        {title}
      </h1>
      {actions !== undefined && <div className="flex shrink-0 gap-2">{actions}</div>}
    </header>
  );
}
