// ==================
// Source Types
// ==================

export type JobSourceId = "dice" | "linkedin" | "indeed" | "glassdoor" | "ziprecruiter"

export interface SourceFilterOption {
  value: string
  label: string
}

export interface SourceFilter {
  name: string
  display_name: string
  type: "text" | "select" | "multiselect" | "range" | "boolean"
  options?: SourceFilterOption[]
  default?: unknown
}

export interface JobSourceConfig {
  id: JobSourceId
  name: string
  display_name: string
  description: string
  icon: string
  color: string
  requires_browser: boolean
  max_results: number
  supported_filters: SourceFilter[]
}

// ==================
// Job Types
// ==================

export interface JobLocation {
  city?: string
  state?: string
  country: string
  region?: string
  display?: string
}

export interface JobSalary {
  min_amount?: number
  max_amount?: number
  currency: string
  period?: string
  display?: string
}

export interface JobSummary {
  id: string
  title: string
  company_name: string
  location: JobLocation
  posted_date?: string
  modified_date?: string
  salary?: JobSalary
  employment_type?: string
  employer_type?: string
  workplace_types: string[]
  is_remote: boolean
  easy_apply: boolean
  is_featured: boolean
  summary?: string
  detail_url: string
  source: JobSourceId
}

export interface JobDetail extends JobSummary {
  description: string
  description_html?: string
  skills: string[]
  requirements: string[]
  benefits: string[]
  company_logo_url?: string
  company_profile_url?: string
  apply_url?: string
  scraped_at: string
}

// ==================
// Pipeline Types
// ==================

export type StageStatus = "idle" | "active" | "complete" | "error"

export interface PipelineStage {
  name: string
  status: StageStatus
  queueSize: number
  processed: number
  errors: number
  workers: any[] | number // Backend sends array of objects, initial state is number
}

export interface PipelineStats {
  throughput: number
  totalErrors: number
  totalRetries: number
  uptime: number
}

// ==================
// Scraping Types
// ==================

export interface ScrapeStats {
  jobs_found: number
  jobs_scraped: number
  jobs_saved: number
  errors: number
  elapsed_seconds: number
  requests_per_second: number
  success_rate: number
  queue_size: number
}

export interface ScrapeResult {
  total_found: number
  jobs_scraped: number
  jobs_saved: number
  errors: number
  duration_seconds: number
  query: string
  started_at?: string
  completed_at?: string
}

// ==================
// Filter Types
// ==================

export type WorkType = "any" | "remote" | "hybrid" | "onsite"
export type EmploymentType = "fulltime" | "contract" | "parttime" | "thirdparty"
export type PostedDate = "any" | "24h" | "3d" | "7d" | "30d"

export interface FilterState {
  location: string
  radius: number
  workType: WorkType
  employmentTypes: EmploymentType[]
  minSalary: number
  maxSalary: number
  postedDate: PostedDate
}

export const defaultFilters: FilterState = {
  location: "",
  radius: 25,
  workType: "any",
  employmentTypes: [],
  minSalary: 0,
  maxSalary: 0,
  postedDate: "any",
}

// ==================
// UI Types
// ==================

export interface SearchHistoryItem {
  query: string
  timestamp: string
  resultCount?: number
}

export interface ActivityEvent {
  id: string
  type: "info" | "success" | "warning" | "error"
  message: string
  timestamp: string
  details?: Record<string, unknown>
}

export interface LogEntry {
  id: string
  level: "DEBUG" | "INFO" | "WARNING" | "ERROR"
  message: string
  timestamp: string
  module?: string
}

export interface DebugMessage {
  id: string
  direction: "in" | "out" | "error"
  type: string
  data: unknown
  timestamp: string
}

export type JobViewMode = "cards" | "list" | "compact" | "stream"

// ==================
// WebSocket Message Types
// ==================

// Base message structure
export interface WSMessage<T = unknown> {
  type: string
  data: T
}

// Connection messages
export interface BrowserReadyData {
  engine: string
  using_playwright: boolean
  timestamp: string
}

// Scrape events
export interface ScrapeStartedData {
  query: string
  limit: number
  fetch_details: boolean
  filters: Record<string, unknown>
  timestamp: string
}

export interface ScrapeCompleteData {
  status: string
  result: ScrapeResult
  jobs: JobDetail[]
  timestamp: string
}

export interface ScrapeErrorData {
  error: string
  duration_seconds: number
  timestamp: string
}

// Stage events
export interface StageStartData {
  stage: string
  message: string
  jobs_queued?: number
  total_jobs?: number
  timestamp: string
}

export interface StageCompleteData {
  stage: string
  jobs_found?: number
  jobs_processed?: number
  jobs_queued?: number
  jobs_saved?: number
  errors?: number
  duration_seconds: number
  timestamp: string
}

// Job events
export interface JobDiscoveredData {
  job: Partial<JobSummary>
  page: number
  timestamp: string
}

export interface JobFetchStartData {
  job_id: string
  title: string
  company: string
  position: number
  total: number
  timestamp: string
}

export interface JobFetchedData {
  job: Partial<JobDetail>
  position: number
  total: number
  duration_seconds: number
  timestamp: string
}

export interface JobFetchErrorData {
  job_id: string
  title: string
  error: string
  position: number
  total: number
  timestamp: string
}

// Progress event
export interface ProgressData {
  stage: string
  current: number
  total: number
  message: string
  percentage: number
  request_id?: string
}

// Log event
export interface LogData {
  level: string
  message: string
  timestamp: string
  module?: string
}

// Pipeline item events
export interface PipelineItemData {
  item_id: string
  stage: string
  status: string
  data?: Record<string, unknown>
  timestamp: string
}

// Stats event
export interface StatsData {
  found: number
  scraped: number
  saved: number
  errors: number
  elapsed: number
  rps: number
  success_rate: number
  queue_size: number
}

// Queue events
export interface SearchItemQueuedData {
  message: string
  item_id: string
  stage: string
  query: string
  limit: number
}

// Union type for all incoming messages
export type IncomingWSMessage =
  | WSMessage<BrowserReadyData>
  | WSMessage<ScrapeStartedData>
  | WSMessage<ScrapeCompleteData>
  | WSMessage<ScrapeErrorData>
  | WSMessage<StageStartData>
  | WSMessage<StageCompleteData>
  | WSMessage<JobDiscoveredData>
  | WSMessage<JobFetchStartData>
  | WSMessage<JobFetchedData>
  | WSMessage<JobFetchErrorData>
  | WSMessage<ProgressData>
  | WSMessage<LogData>
  | WSMessage<PipelineItemData>
  | WSMessage<StatsData>
  | WSMessage<SearchItemQueuedData>
  | WSMessage<{ message: string }>

// Outgoing message types
export interface StartScrapeMessage {
  type: "start"
  data: {
    query: string
    limit: number
    filters?: Partial<FilterState>
    source?: JobSourceId
  }
}

export interface StopScrapeMessage {
  type: "stop"
}

export interface PingMessage {
  type: "ping"
}

export interface CancelMessage {
  type: "cancel"
  data: {
    item_id: string
  }
}

export interface PipelineStatusMessage {
  type: "pipeline_status"
}

export type OutgoingWSMessage =
  | StartScrapeMessage
  | StopScrapeMessage
  | PingMessage
  | CancelMessage
  | PipelineStatusMessage

// ==================
// API Response Types
// ==================

export interface HealthResponse {
  status: string
  timestamp: string
  database_connected: boolean
  pipeline_running: boolean
}

export interface JobsResponse {
  jobs: JobDetail[]
  total: number
  limit: number
  skip: number
}

export interface PipelineResponse {
  stages: Record<string, PipelineStage>
  running: boolean
  paused: boolean
}

export interface DeleteResponse {
  status: string
  message: string
  deleted_count: number
}
