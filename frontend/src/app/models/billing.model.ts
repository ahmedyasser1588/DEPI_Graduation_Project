export type PlanTier = 'free' | 'pay_as_you_hire' | 'scale';

export interface BillingLineItem {
  agent_id: string;
  name: string;
  title: string;
  monthly_price: number;
}

export interface WorkspaceSubscription {
  workspace_id: string;
  plan: PlanTier;
  hired_agents_count: number;
  monthly_amount: number;
  is_active: boolean;
  next_billing_date?: string;
  line_items?: BillingLineItem[];
}
