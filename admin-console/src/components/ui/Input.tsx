import { InputHTMLAttributes, forwardRef } from "react";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  ({ className = "", ...props }, ref) => (
    <input
      ref={ref}
      className={`w-full rounded-sm border border-line bg-ink px-3 py-2 text-sm text-paper placeholder:text-muted focus:outline-none focus:border-signal ${className}`}
      {...props}
    />
  )
);
Input.displayName = "Input";
