/** Shapes returned by the PaySplit API. Amounts are integer kobo. */

export type KycStatus = "unverified" | "pending" | "verified" | "failed";

export type User = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  phone: string;
  country: string;
  pay_day: number | null;
  automation_enabled: boolean;
  kyc_status: KycStatus;
  email_verified: boolean;
  date_joined: string;
  employer?: string;
  expected_salary?: number | null;
};

export type AuthResponse = { access: string; refresh: string; user: User };

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] };
