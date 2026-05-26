export type PasswordRequirement = {
  key: string;
  label: string;
  isMet: boolean;
};

export function getPasswordRequirements(password: string): PasswordRequirement[] {
  return [
    {
      key: "length",
      label: "At least 8 characters",
      isMet: password.length >= 8,
    },
    {
      key: "uppercase",
      label: "One uppercase letter",
      isMet: /[A-Z]/.test(password),
    },
    {
      key: "number",
      label: "One number",
      isMet: /\d/.test(password),
    },
    {
      key: "special",
      label: "One special character",
      isMet: /[^A-Za-z0-9]/.test(password),
    },
  ];
}

export function isPasswordPolicySatisfied(password: string): boolean {
  return getPasswordRequirements(password).every((requirement) => requirement.isMet);
}
