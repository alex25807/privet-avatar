import { type FormEvent, type PropsWithChildren } from "react";

type ButtonProps = PropsWithChildren<{
  onClick?: () => void;
  type?: "button" | "submit";
  variant?: "primary" | "secondary";
  disabled?: boolean;
}>;

export const Button = ({ children, type = "button", onClick, variant = "primary", disabled }: ButtonProps) => (
  <button className={`btn btn-${variant}`} type={type} onClick={onClick} disabled={disabled}>
    {children}
  </button>
);

type CardProps = PropsWithChildren<{ title?: string }>;
export const Card = ({ title, children }: CardProps) => (
  <section className="card">
    {title ? <h2>{title}</h2> : null}
    {children}
  </section>
);

type InputStepProps = {
  label: string;
  value: string;
  submitLabel: string;
  loading?: boolean;
  onChange: (value: string) => void;
  onSubmit: () => void;
};

export const InputStep = ({ label, value, submitLabel, loading, onChange, onSubmit }: InputStepProps) => {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit();
  };

  return (
    <form onSubmit={submit} className="form">
      <label className="label">
        {label}
        <input value={value} onChange={(event) => onChange(event.target.value)} />
      </label>
      <Button type="submit" disabled={loading || !value.trim()}>
        {loading ? "Отправляем..." : submitLabel}
      </Button>
    </form>
  );
};
