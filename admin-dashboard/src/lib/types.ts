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
