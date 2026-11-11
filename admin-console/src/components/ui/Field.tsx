import { LabelHTMLAttributes, ReactNode } from "react";

interface Props extends LabelHTMLAttributes<HTMLLabelElement> {
  label: string;
  children: ReactNode;
  error?: string;
}

export function Field({ label, children, error, ...props }: Props) {
  return (
    <label className="block space-y-1.5" {...props}>
      <span className="text-sm text-muted">{label}</span>
      {children}
      {error && <span className="block text-sm text-danger">{error}</span>}
    </label>
  );
}
