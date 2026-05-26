export type AuthMode = "login" | "register";

export type User = {
  id: string;
  email: string;
  full_name: string | null;
  platform_role: "admin" | "user";
  is_active: boolean;
};

export type AuthResponse = {
  access_token: string;
  refresh_token: string;
  token_type: "bearer";
  user: User;
};

export type Workspace = {
  id: string;
  name: string;
  slug: string;
  role: "owner" | "admin" | "member";
};
