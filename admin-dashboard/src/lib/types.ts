export interface Settings { whatsapp: string; service_area: string; environment: string; data_mode: string; read_only: boolean; production_payments_supported: boolean; providers: { name: string; mode: string; enabled: boolean }[]; gateway: { expected_model: string; verified: boolean } }
export interface Summary extends DatabaseProvenance { total_orders: number; pending_orders: number; verified_payments: number; real_revenue_idr: number; simulation_revenue_idr: number; revenue_note: string; mock_vouchers: number; production_credential_records: number; pending_deliveries: number; chart: { date: string; orders: number; verified_payments: number }[]; timezone: string; generated_at: string }
export interface Order { id: string; created_at: string; package_code: string; amount_idr: number; status: string; providers: string[] }
export interface Payment { id: string; order_id: string; provider: string; mode: string; status: string; raw_status: string; amount_idr: number; paid_at: string | null; verified: boolean; verified_event_count: number; reference: string | null; external_transaction_id: string | null }
export interface Voucher { id: string; order_id: string; username: string; package_code: string; user_group_id: number | null; quota_mb: number; duration_minutes: number; speed_mbps: number; max_devices: number; mode: string; created_at: string; provisioning_status: string; delivery_status: string }
export interface Package { display_name: string; auth_profile_id: string | null; shared_quota: boolean; mock_only: boolean; code: string; price_idr: number; user_group_id: number | null; quota_mb: number; duration_minutes: number; max_devices: number; speed_mbps: number }
export interface Page<T> extends DatabaseProvenance { items: T[]; total: number; page: number; page_size: number; note?: string }
export interface Fulfillment { mode: 'MOCK'; flow: 'ACCOUNT' | 'VOUCHER'; stage: string; requires_attention: boolean; provisioning_status: string; delivery_status: string; renewal_status: string | null }
export interface Detail extends Order, DatabaseProvenance { fulfillment?: Fulfillment | null; payments: Payment[]; history: { time: string; label: string; source: string }[]; history_note: string }


export type DataSource = 'MOCK' | 'DATABASE' | 'RUIJIE_READ_ONLY'
export type VerificationStatus = 'VERIFIED' | 'UNVERIFIED' | 'ASSOCIATION_UNVERIFIED' | 'UNKNOWN'
export type FreshnessStatus = 'FRESH' | 'STALE' | 'UNKNOWN'
export type Completeness = 'COMPLETE' | 'PARTIAL' | 'UNKNOWN'
export interface Provenance { source: DataSource; verification_status: VerificationStatus; evidence: string | null; observed_at: string | null; fetched_at: string; freshness_status: FreshnessStatus; tenant_id: string | null; network_id: number | null }
export interface VoucherDevice { client_id: string | null; ip: string | null; mac: string | null; status: 'ONLINE' | 'OFFLINE' | 'UNKNOWN'; last_seen: string | null; hostname: string | null; gateway: string | null }
export interface DeviceSnapshot extends Provenance {
  contract_version: '2'; mode: 'MOCK'; identity_source: 'DATABASE'; entitlement_source: 'DATABASE'; live_verified: false;
  voucher_id: string; account_id: string | null; remote_voucher_uuid: string | null; remote_account_uuid: string | null; profile_id: string | null;
  package_code: string; package_name: string; quota_total_mb: number | null; quota_used_mb: number | null; quota_remaining_mb: number | null; quota_unit: 'MB' | 'UNKNOWN'; accounting_unit: 'MB' | 'UNKNOWN';
  duration_minutes: number | null; duration_unit: 'MINUTES' | 'UNKNOWN'; activated_at: string | null; expires_at: string | null;
  max_devices: number | null; max_device_count: number | null; online_count: number | null; bound_client_count: number | null; bound_device_count: number | null; network_client_count: number | null; unverified_client_count: number | null;
  collection_status: Completeness; returned_count: number | null; total_count: number | null; association_status: string; availability: 'AVAILABLE' | 'UNAVAILABLE'; devices: VoucherDevice[]; updated_at: string
}

export interface DatabaseProvenance extends Omit<Partial<Provenance>, "source"> { source?: "DATABASE"; collection_status?: Completeness; returned_count?: number }


export interface ReadOnlyPagination { start: number; page_size: number; returned_count: number; total_count: number | null; completeness: Completeness }
export interface NetworkInventory<T> extends Provenance { live_transport_active: boolean; pagination: ReadOnlyPagination; requested_network_id: number; items: T[] }
export interface NetworkDevice { device_id: string | null; name: string | null; product_model: string | null; common_type: string | null; group_id: number | null; local_ip: string | null; mac: string | null; online_status: 'ONLINE' | 'OFFLINE' | 'UNKNOWN'; vendor_online_status: string | null; firmware: string | null; observed_at: string | null }
export interface NetworkClient { mac: string | null; ip: string | null; hostname: string | null; gateway_ap_id: string | null; gateway_ap_name: string | null; online_status: 'ONLINE'; observed_at: string | null; remote_voucher_uuid: null; remote_account_uuid: null; profile_id: null; association_status: 'ASSOCIATION_UNVERIFIED' }

export interface NetworkAiCapabilityItem {
  component: 'RUIJIE_OPEN_API' | 'STARLINK_TERMINAL' | 'CONTROLLER_POLICY_ENGINE';
  capability: string;
  status:
    | 'VERIFIED_LIVE'
    | 'MOCK_VERIFIED'
    | 'DOCUMENTED_UNVERIFIED'
    | 'BLOCKED_EXTERNAL'
    | 'UNSUPPORTED_BY_VENDOR'
    | 'BLOCKED_BY_SAFETY_POLICY'
    | 'SIMULATED_ONLY'
    | 'PENDING_HARDWARE_EVIDENCE'
    | 'VERIFIED_READ_ONLY';
  details: string;
}

export interface NetworkAiTelemetrySnapshot {
  observed_at: string | null;
  fetched_at: string;
  freshness: 'FRESH' | 'STALE' | 'UNAVAILABLE';
  current_metrics: {
    observed_at: string;
    source: string;
    freshness: string;
    active_clients: number | null;
    download_mbps: number | null;
    upload_mbps: number | null;
    latency_ms: number | null;
    packet_loss_pct: number | null;
    wan_ip: string | null;
    dishy_connected: boolean | null;
    gateway_connected: boolean | null;
  };
  available_metrics: string[];
  missing_metrics: string[];
  telemetry_note: string;
}

export interface NetworkAiRecommendation {
  recommendation_id: string;
  created_at: string;
  target_package: string;
  current_nominal_mbps: number;
  nominal_ceiling_mbps?: number;
  recommended_limit_mbps: number;
  heuristic_min_usable_mbps?: number;
  guaranteed_floor_mbps: number;
  action: 'MAINTAIN' | 'SHAPE_DOWN' | 'RESTORE_UP' | 'FREEZE';
  reason: string;
  reasons: string[];
  confidence_score: number;
}

export interface NetworkAiStateResponse {
  mode: 'MOCK';
  source: 'DATABASE';
  controller_state: {
    mode: 'DRY_RUN' | 'SIMULATION_ONLY' | 'READ_ONLY';
    emergency_disabled: boolean;
    cooldown_remaining_seconds: number;
    active_congestion_level: 'HEALTHY' | 'ELEVATED' | 'CONGESTED' | 'CRITICAL' | 'UNKNOWN';
    active_policies: Record<string, number>;
    last_adjustment_at: string | null;
    can_adjust: boolean;
    cannot_adjust_reason: string | null;
    rollback_available: boolean;
  };
  telemetry_snapshot: NetworkAiTelemetrySnapshot;
  congestion_analysis: {
    analyzed_at: string;
    level: 'HEALTHY' | 'ELEVATED' | 'CONGESTED' | 'CRITICAL' | 'UNKNOWN';
    sustained_samples: number;
    trend: string;
    primary_bottleneck: string;
    reasons: string[];
    recommendations: NetworkAiRecommendation[];
  };
  recommendations: NetworkAiRecommendation[];
}

export interface NetworkAiSimulationResult {
  simulation_id: string;
  scenario_id: string;
  executed_at: string;
  mode_tag: 'SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT';
  before_metrics: Record<string, unknown>;
  after_metrics: Record<string, unknown>;
  congestion_analysis: Record<string, unknown>;
  proposed_adjustments: {
    adjustment_id: string;
    applied_at: string;
    package_code: string;
    previous_limit_mbps: number;
    new_limit_mbps: number;
    guaranteed_floor_mbps: number;
    dry_run: boolean;
    applied_reason: string;
  }[];
  summary: string;
}

export interface NetworkAiHistoryResponse {
  mode: 'MOCK';
  source: 'DATABASE';
  total_simulations: number;
  simulations: NetworkAiSimulationResult[];
  rollback_available: boolean;
}

export interface NetworkAiCapabilitiesResponse {
  mode: 'MOCK';
  source: 'DATABASE';
  total: number;
  items: NetworkAiCapabilityItem[];
}

export interface OpsHealthPanelResponse {
  generated_at: string;
  read_only: boolean;
  doku_status: {
    mode: string;
    production_enabled: boolean;
    checkout_enabled: boolean;
    checkout_credentials_present: boolean;
    snap_enabled: boolean;
    snap_credentials_present: boolean;
  };
  outbox_stats: Record<string, number>;
  awaiting_stock_count: number;
  incident_alerts: { severity: string; code: string; message: string }[];
  refunds: {
    refund_id: string;
    order_id: string;
    amount_idr: number;
    action: string;
    status_transition: string;
    operator_id: string;
    created_at: string;
  }[];
  audit_logs: {
    audit_id: string;
    action: string;
    package_code: string;
    order_id: string;
    operator_id: string;
    reason: string;
    created_at: string;
  }[];
}

export interface RealInventoryTotals {
  total: number;
  available: number;
  reserved: number;
  assigned: number;
  issued: number;
  invalid: number;
  quarantined: number;
}

export interface RealInventoryPackage {
  package_code: string;
  display_name: string;
  price_idr: number;
  quota_mb: number;
  duration_minutes: number;
  max_devices: number;
  speed_mbps: number;
  available: number;
  reserved: number;
  assigned: number;
  invalid: number;
  quarantined: number;
  total: number;
  low_stock_warning: boolean;
}

export interface RealInventoryBatch {
  batch_id: string;
  total_count: number;
  imported_at: string;
}

export interface RealInventoryItem {
  inventory_id: string;
  package_code: string;
  masked_voucher_code: string;
  status: string;
  assigned_order_id: string;
  created_at: string;
}

export interface RealInventoryAuditLog {
  ledger_id: string;
  package_code: string;
  action: string;
  before_status: string | null;
  after_status: string | null;
  order_id: string;
  operator_id: string;
  reason: string;
  created_at: string;
}

export interface ReplenishmentProposalItem {
  package_code: string;
  display_name: string;
  current_available_stock: number;
  staged_stock: number;
  low_stock_threshold: number;
  target_batch_size: number;
  max_inventory_cap: number;
  proposed_quantity: number;
  urgency: 'CRITICAL' | 'WARNING' | 'HEALTHY';
  notes: string;
  user_group_id: number;
  auth_profile_id: string;
}

export interface StagedVoucherItem {
  staging_id: string;
  operation_id: string;
  package_code: string;
  user_group_id: number;
  provider_uuid: string;
  masked_code: string;
  code_hash: string;
  status: string;
  is_sellable: boolean;
  created_at: string;
  approved_by?: string;
  approved_at?: string;
}

export interface ReplenishmentSummary {
  circuit_breaker_status: string;
  live_writes_disabled: boolean;
  auto_replenishment_enabled: boolean;
  stop_sale_enabled: boolean;
  daily_created_count: number;
  daily_creation_limit: number;
  proposals: ReplenishmentProposalItem[];
  staged_vouchers: StagedVoucherItem[];
  pending_approvals_count: number;
  reconciliation_status: string;
}

export interface RealInventoryResponse {
  generated_at: string;
  totals: RealInventoryTotals;
  awaiting_stock_count: number;
  packages: RealInventoryPackage[];
  batch_history: RealInventoryBatch[];
  recent_items: RealInventoryItem[];
  audit_logs: RealInventoryAuditLog[];
  replenishment?: ReplenishmentSummary;
}



