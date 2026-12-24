import type { ReactNode } from "react";

interface InlineCodeProps {
  children: ReactNode;
  className?: string;
}

export default function InlineCode({ children, className }: InlineCodeProps) {
  return (
    <code className={className === undefined ? "font-mono text-zinc-200" : `font-mono text-zinc-200 ${className}`}>
      {children}
    </code>
  );
}
