import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Paginated } from "./types";

/* ---------- Types (amounts in kobo) ---------- */

export type Balances = {
  collection: number;
  savings: number;
  in_transit: number;
  total_held: number;
  paid_out: number;
  fees_paid: number;
  currency: string;
};

export type Wallet = {
  id: string;
  name: string;
  category: string;
  target_amount: number | null;
  balance: number;
  is_archived: boolean;
  created_at: string;
};

export type Beneficiary = {
  id: string;
  name: string;
  bank_code: string;
  bank_name: string;
  account_number: string;
  resolved_account_name: string;
  verified: boolean;
  created_at: string;
};

export type Rule = {
  id: string;
  name: string;
  wallet: string | null;
  beneficiary: string | null;
  destination_type: "wallet" | "beneficiary";
  destination_name: string;
  rule_type: "fixed" | "percent";
  value: number;
  priority: number;
  is_active: boolean;
  created_at: string;
};

export type FeedItem = {
  id: string;
  kind: "pay_in" | "wallet" | "beneficiary";
  direction: "in" | "out";
  title: string;
  reference: string;
  amount: number;
  signed_amount: number;
  fee: number;
  status: string;
  occurred_at: string;
  cycle_key: string;
};

export type Feed = { count: number; page: number; page_size: number; results: FeedItem[] };

export type FeedParams = {
  kind?: string;
  status?: string;
  wallet?: string;
  beneficiary?: string;
  search?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
};

export type Analytics = {
  months: { month: string; pay_ins: number; to_wallets: number; to_beneficiaries: number; fees: number }[];
  current_cycle: {
    cycle_key: string;
    status: "pending" | "completed" | null;
    pay_in_amount: number;
    total_allocated: number;
    leftover: number;
    to_wallets: number;
    to_beneficiaries: number;
    by_destination: { destination_type: string; destination_name: string; amount: number }[];
  };
  next_split_date: string | null;
};

export type CollectionAccount = {
  status: string;
  currency: string;
  bank_name: string;
  bank_code: string;
  account_number: string;
  account_name: string;
  created_at: string;
};

export type Notification = {
  id: string;
  type: "pay_in_received" | "split_completed" | "transfer_failed" | "kyc_result" | "general";
  title: string;
  body: string;
  data: Record<string, unknown>;
  read_at: string | null;
  created_at: string;
};

/* ---------- Query keys + hooks ---------- */

export const keys = {
  balances: ["balances"] as const,
  wallets: ["wallets"] as const,
  beneficiaries: ["beneficiaries"] as const,
  rules: ["rules"] as const,
  feed: (p: FeedParams) => ["transactions", p] as const,
  transaction: (id: string) => ["transaction", id] as const,
  analytics: (months: number) => ["analytics", months] as const,
  collectionAccount: ["collection-account"] as const,
  notifications: ["notifications"] as const,
  unread: ["notifications", "unread"] as const,
  banks: ["banks"] as const,
};

/** Money-related data: everything that changes when money moves. */
export const MONEY_KEYS = [keys.balances, keys.wallets, ["transactions"], ["analytics"], ["transaction"], keys.notifications];

export const useBalances = () => useQuery({ queryKey: keys.balances, queryFn: () => api<Balances>("/api/balances/") });

export const useWallets = () =>
  useQuery({ queryKey: keys.wallets, queryFn: async () => (await api<Paginated<Wallet>>("/api/wallets/")).results });

export const useBeneficiaries = () =>
  useQuery({
    queryKey: keys.beneficiaries,
    queryFn: async () => (await api<Paginated<Beneficiary>>("/api/beneficiaries/")).results,
  });

export const useRules = () =>
  useQuery({ queryKey: keys.rules, queryFn: async () => (await api<Paginated<Rule>>("/api/rules/")).results });

export function toQuery(params: Record<string, string | number | undefined>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "" && v !== "all") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const useFeed = (params: FeedParams) =>
  useQuery({
    queryKey: keys.feed(params),
    queryFn: () => api<Feed>(`/api/transactions/${toQuery(params)}`),
    placeholderData: keepPreviousData,
  });

export const useAnalytics = (months = 6) =>
  useQuery({ queryKey: keys.analytics(months), queryFn: () => api<Analytics>(`/api/analytics/summary/?months=${months}`) });

export const useCollectionAccount = (enabled: boolean) =>
  useQuery({
    queryKey: keys.collectionAccount,
    queryFn: () => api<CollectionAccount>("/api/collection-account/"),
    enabled,
    retry: false,
  });

export const useNotifications = () =>
  useQuery({
    queryKey: keys.notifications,
    queryFn: async () => (await api<Paginated<Notification>>("/api/notifications/")).results,
  });
