export type UserRole = 'ADMIN' | 'USER';

export interface User {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  role: UserRole;
  is_active: boolean;
  is_superuser?: boolean;
  sign_in_count?: number;
  last_sign_in_at?: string | null;
  current_active_workspace_id?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface UserRegisterRequest {
  email: string;
  password: string;
  full_name: string;
  workspace_name?: string;
  industry?: string;
  brand_description?: string;
}

export interface UserLoginRequest {
  email: string;
  password: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface GoogleAuthUrlResponse {
  authorization_url: string;
  state: string;
  redirect_uri: string;
}

export interface GoogleAuthExchangeRequest {
  code: string;
  state: string;
  redirect_uri: string;
  id_token: string | null;
}

export interface UserProfileUpdateRequest {
  full_name?: string;
  avatar_url?: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}
