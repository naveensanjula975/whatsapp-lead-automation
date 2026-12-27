/**
 * API types used by the interface. `npm run generate:api` writes the full generated schema to
 * api-schema.d.ts; compare against it when the backend changes.
 */

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export type Role = "owner" | "manager" | "sales_agent" | "support_agent";

export type Permission =
  | "business:read" | "business:manage" | "team:manage" | "billing:manage" | "integrations:manage"
  | "conversations:read" | "conversations:reply" | "customers:read" | "customers:write"
  | "customers:delete" | "leads:read" | "leads:write" | "data:export" | "catalog:read"
  | "catalog:write" | "orders:write" | "automations:manage" | "knowledge:manage" | "analytics:read";

export interface BusinessAccess {
  id: string;
  name: string;
  role: Role;
  permissions: Permission[];
  is_demo: boolean;
}

export interface AccountUser {
  id: string;
  email: string | null;
  name: string | null;
  disabled: boolean;
  created_at: string;
  last_seen_at: string | null;
}

export interface Session {
  user: AccountUser;
  email_verified: boolean;
  is_super_admin: boolean;
  businesses: BusinessAccess[];
}

export interface OpeningInterval {
  day: number;
  opens: string;
  closes: string;
}

export interface Business {
  id: string;
  name: string;
  industry: string;
  description: string;
  timezone: string;
  currency: string;
  contact: { phone: string | null; email: string | null; website: string | null; address: string | null };
  opening_hours: OpeningInterval[];
  delivery_info: string;
  return_policy: string;
  payment_methods: string[];
  ai: {
    enabled: boolean;
    model: string | null;
    instructions: string;
    confidence_threshold: number;
    handover_on_complaint: boolean;
  };
  messaging: {
    max_automated_per_day: number;
    max_marketing_templates_per_week: number;
    quick_replies: string[];
  };
  scoring: {
    base_score: number;
    ad_lead_bonus: number;
    warm_threshold: number;
    hot_threshold: number;
    max_ai_adjustment: number;
  };
  /** null keeps customers until someone deletes them. Changing it needs `customers:delete`. */
  privacy: { delete_inactive_after_days: number | null };
  healthcare_review_approved: boolean;
  is_demo: boolean;
}

export const LEAD_STATUSES = [
  "new", "contacted", "qualified", "interested", "negotiating", "converted", "lost",
] as const;
export type LeadStatus = (typeof LEAD_STATUSES)[number];
export type Temperature = "hot" | "warm" | "cold";
export const LEAD_SOURCES = ["whatsapp_ad", "whatsapp_organic", "lead_form", "manual"] as const;
export type LeadSource = (typeof LEAD_SOURCES)[number];

export interface Lead {
  id: string;
  customer_id: string;
  name: string;
  phone: string | null;
  email: string | null;
  source: LeadSource;
  referral: {
    ad_id: string | null;
    source_url: string | null;
    headline: string | null;
    body: string | null;
    ctwa_clid: string | null;
    first_contact_at: string;
  } | null;
  interested_products: string[];
  score: number;
  temperature: Temperature;
  status: LeadStatus;
  assigned_to: string | null;
  conversation_id: string | null;
  tags: string[];
  estimated_value_minor: number | null;
  currency: string;
  last_interaction_at: string;
  created_at: string;
  suggested_details: Record<string, string>;
  is_synthetic: boolean;
}

export interface Activity {
  id: string;
  kind: string;
  text: string;
  actor: string;
  created_at: string;
}

export type Consent = "unknown" | "inbound" | "opted_in" | "opted_out";

export interface Customer {
  id: string;
  name: string;
  phone: string | null;
  email: string | null;
  language: string | null;
  consent: Consent;
  consent_source: string | null;
  consent_at: string | null;
  tags: string[];
  active_lead_id: string | null;
  last_inbound_at: string | null;
  created_at: string;
  is_synthetic: boolean;
}

export type Mode = "ai" | "assisted" | "human";

export interface Conversation {
  id: string;
  customer_id: string;
  lead_id: string | null;
  customer_name: string;
  customer_phone: string | null;
  mode: Mode;
  status: "open" | "resolved";
  needs_human: boolean;
  assigned_to: string | null;
  unread_count: number;
  last_message_text: string;
  last_message_at: string;
  last_inbound_at: string | null;
  summary: string | null;
  is_synthetic: boolean;
}

export type MessageStatus = "received" | "queued" | "sending" | "sent" | "delivered" | "read" | "failed";

export interface Message {
  id: string;
  conversation_id: string;
  direction: "in" | "out";
  sender: "customer" | "agent" | "ai" | "automation" | "system";
  sender_id: string | null;
  kind: string;
  text: string;
  content: { kind: string; url?: string; filename?: string | null } | null;
  attachment: { mime_type: string | null; filename: string | null; storage_path: string | null } | null;
  status: MessageStatus;
  error_code: string | null;
  is_simulated: boolean;
  created_at: string;
}

export interface InternalNote {
  id: string;
  author: string;
  text: string;
  created_at: string;
}

export interface Member {
  id: string;
  uid: string;
  role: Role;
  email: string | null;
  name: string | null;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
}

export interface Variant {
  id?: string;
  size: string | null;
  colour: string | null;
  sku: string | null;
  price_minor: number | null;
  stock: number;
}

export interface Product {
  id: string;
  name: string;
  description: string;
  category: string;
  currency: string;
  price_minor: number;
  discount_percent: number;
  image_urls: string[];
  variants: (Variant & { id: string })[];
}

export type OrderStatus = "pending" | "confirmed" | "shipped" | "delivered" | "cancelled";

export interface Order {
  id: string;
  number: string;
  customer_id: string;
  lines: { product_id: string; name: string; option: string; quantity: number; unit_price_minor: number }[];
  subtotal_minor: number;
  delivery_fee_minor: number;
  total_minor: number;
  currency: string;
  delivery: { recipient: string; phone: string; address: string; city: string; notes: string };
  payment_method: string;
  payment_status: "unpaid" | "paid" | "refunded";
  status: OrderStatus;
  created_at: string;
  is_synthetic: boolean;
}

export interface MessageTemplate {
  id: string;
  name: string;
  language: string;
  category: "MARKETING" | "UTILITY";
  body: string;
  variable_count: number;
  status: "draft" | "pending" | "approved" | "rejected" | "paused" | "disabled";
  rejection_reason: string | null;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  kind: "text" | "faq" | "pdf" | "csv" | "website";
  status: "processing" | "ready" | "failed";
  source_url: string | null;
  size_bytes: number;
  chunk_count: number;
  error: string | null;
  created_at: string;
}

export interface Notification {
  id: string;
  kind: string;
  title: string;
  link: string | null;
  read_by: string[];
  created_at: string;
}

export interface WhatsAppNumber {
  id: string;
  waba_id: string;
  display_phone_number: string;
  verified_name: string;
  quality_rating: string | null;
  is_mock: boolean;
}

export interface Integrations {
  whatsapp_numbers: WhatsAppNumber[];
  marketing: { page_id: string | null; opt_in_field: string; is_mock: boolean } | null;
  whatsapp_is_mock: boolean;
  ai_is_mock: boolean;
  marketing_is_mock: boolean;
  webhook_path: string;
}

type Counters = Record<string, number>;

export interface AnalyticsReport {
  start: string;
  end: string;
  all_leads: number;
  all_conversations: number;
  totals: Counters;
  days: { date: string; counters: Counters }[];
  by_source: Record<string, Counters>;
  by_ad: Record<string, Counters>;
  by_agent: Record<string, Counters>;
  conversion_rate: number | null;
  average_response_seconds: number | null;
  delivery_success_rate: number | null;
  estimated_ai_cost_usd: number | null;
  funnel: { stage: string; count: number }[];
}

export interface CampaignRow {
  campaign_id: string | null;
  campaign_name: string;
  ad_ids: string[];
  leads: number;
  qualified: number;
  converted: number;
  revenue_minor: number;
  spend_minor: number | null;
  spend_currency: string | null;
  cost_per_lead_minor: number | null;
  cost_per_conversion_minor: number | null;
  return_on_ad_spend: number | null;
  is_simulated: boolean;
}

export type Metric =
  | "whatsapp_numbers" | "team_members" | "monthly_messages" | "monthly_ai_tokens" | "automations"
  | "knowledge_bytes";

export interface Plan {
  id: string;
  name: string;
  limits: Record<Metric, number | null>;
  features: string[];
}

export interface Subscription {
  id: string;
  plan: string;
  status: "trialing" | "active" | "past_due" | "cancelled";
  trial_ends_at: string | null;
}

export interface Usage {
  period: string;
  subscription: Subscription;
  plan: Plan;
  used: Record<Metric, number>;
  limits: Record<Metric, number | null>;
}

// --- Automations ---

export type Trigger =
  | "message_received" | "ad_lead_created" | "keyword_detected" | "lead_status_changed"
  | "customer_inactive" | "order_confirmed" | "appointment_approaching" | "business_hours_changed";

interface GraphNodeBase {
  id: string;
  position: { x: number; y: number };
}

export interface TriggerNode extends GraphNodeBase {
  type: "trigger";
  trigger: Trigger;
  keywords?: string[];
  to_status?: LeadStatus | null;
  inactive_hours?: number;
  hours_before?: number;
  becomes?: "open" | "closed";
}

export type ConditionField =
  | "language" | "lead_score" | "lead_status" | "source" | "ad_id" | "product_interest" | "business_open"
  | "consent" | "window_open" | "assigned_agent" | "is_first_message";
export type Operator =
  | "equals" | "not_equals" | "at_least" | "at_most" | "contains" | "is_true" | "is_false" | "is_set";

export interface ConditionNode extends GraphNodeBase {
  type: "condition";
  field: ConditionField;
  operator: Operator;
  value?: string | number | null;
}

export type ActionKind =
  | "send_message" | "send_template" | "generate_ai_reply" | "update_lead_status" | "add_tag"
  | "assign_agent" | "schedule_followup" | "notify_staff" | "create_task" | "stop_automation";

export interface WorkflowAction {
  kind: ActionKind;
  text?: string | null;
  template_id?: string | null;
  status?: LeadStatus;
  tag?: string;
  uid?: string;
  delay_minutes?: number;
  only_interested?: boolean;
}

export interface ActionNode extends GraphNodeBase {
  type: "action";
  action: WorkflowAction;
}

export type GraphNode = TriggerNode | ConditionNode | ActionNode;

export interface GraphEdge {
  source: string;
  target: string;
  branch?: "yes" | "no" | null;
}

export interface Graph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface Automation {
  id: string;
  name: string;
  status: "draft" | "active" | "paused";
  draft: Graph;
  live: Graph | null;
  version: number;
  trigger: Trigger | null;
  updated_at: string;
}

export interface AutomationRun {
  id: string;
  automation_id: string;
  automation_name: string;
  version: number;
  event_type: Trigger;
  status: "running" | "completed" | "failed" | "cancelled";
  steps: { node_id: string; outcome: string; at: string }[];
  error: string | null;
  created_at: string;
}

export interface GraphProblem {
  node_id: string | null;
  message: string;
}
