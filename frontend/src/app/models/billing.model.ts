export type PlanTier = 'FREE' | 'PAY_AS_YOU_HIRE' | 'SCALE';

export interface WorkspaceSubscription {
  workspace_id: string;
  plan: PlanTier;
  hired_agents_count: number;
  monthly_amount: number;
  is_active: boolean;
  next_billing_date?: string;
}
