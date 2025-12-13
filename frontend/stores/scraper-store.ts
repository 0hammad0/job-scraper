import { create } from "zustand"
import { persist } from "zustand/middleware"
import { useShallow } from "zustand/shallow"
import {
  JobDetail,
  JobSummary,
  FilterState,
  defaultFilters,
  ScrapeStats,
  PipelineStage,
  ActivityEvent,
  LogEntry,
  DebugMessage,
  SearchHistoryItem,
  StageStatus,
  JobViewMode,
} from "@/lib/types"
import { generateId } from "@/lib/utils"

// ==================
// State Interface
// ==================

interface ScraperState {
  // Connection
  connected: boolean
  connecting: boolean
  reconnectAttempts: number

  // Scraping
  scraping: boolean
  currentQuery: string
  currentLimit: number
  currentFilters: Partial<FilterState>
  startTime: number | null
  elapsedSeconds: number

  // Stats
  stats: ScrapeStats

  // Jobs
  discoveredJobs: JobSummary[]
  fetchedJobs: JobDetail[]
  savedJobs: JobDetail[]
  selectedJobIds: Set<string>
  loadingJobs: boolean

  // Pipeline
  pipelineStages: Record<string, PipelineStage>
  pipelinePaused: boolean

  // Filters
  filters: FilterState
  searchHistory: SearchHistoryItem[]

  // UI
  theme: "light" | "dark"
  sidebarOpen: boolean
  jobViewMode: JobViewMode
  selectedJob: JobDetail | null
  showDeleteConfirm: boolean
  deleteTarget: "selected" | "all" | null

  // Feeds
  activityEvents: ActivityEvent[]
  logs: LogEntry[]
  debugMessages: DebugMessage[]
  autoScrollLogs: boolean

  // Actions
  setConnected: (connected: boolean) => void
  setConnecting: (connecting: boolean) => void
  incrementReconnectAttempts: () => void
  resetReconnectAttempts: () => void

  startScraping: (query: string, limit: number, filters?: Partial<FilterState>) => void
  stopScraping: () => void
  updateElapsedTime: () => void

  updateStats: (stats: Partial<ScrapeStats>) => void
  resetStats: () => void

  addDiscoveredJob: (job: JobSummary) => void
  addFetchedJob: (job: JobDetail) => void
  addSavedJob: (job: JobDetail) => void
  setSavedJobs: (jobs: JobDetail[]) => void
  setLoadingJobs: (loading: boolean) => void
  clearJobs: () => void
  toggleJobSelection: (jobId: string) => void
  selectAllJobs: (jobIds: string[]) => void
  clearJobSelection: () => void
  removeJob: (jobId: string) => void
  removeSelectedJobs: () => void

  updatePipelineStage: (stageName: string, update: Partial<PipelineStage>) => void
  setPipelinePaused: (paused: boolean) => void
  resetPipeline: () => void

  setFilters: (filters: Partial<FilterState>) => void
  resetFilters: () => void
  addSearchHistory: (query: string, resultCount?: number) => void
  clearSearchHistory: () => void

  setTheme: (theme: "light" | "dark") => void
  toggleTheme: () => void
  setSidebarOpen: (open: boolean) => void
  setJobViewMode: (mode: JobViewMode) => void
  setSelectedJob: (job: JobDetail | null) => void
  setShowDeleteConfirm: (show: boolean, target?: "selected" | "all") => void

  addActivityEvent: (event: Omit<ActivityEvent, "id">) => void
  clearActivityEvents: () => void
  addLog: (log: Omit<LogEntry, "id">) => void
  clearLogs: () => void
  addDebugMessage: (msg: Omit<DebugMessage, "id">) => void
  clearDebugMessages: () => void
  setAutoScrollLogs: (autoScroll: boolean) => void

  // State sync (for page reload/reconnect)
  syncState: (state: PipelineSyncState) => void
}

// Type for state sync from backend
export interface PipelineSyncState {
  running: boolean
  paused: boolean
  active_scrapes: Record<string, {
    expected: number
    saved: number
    errors: number
    query: string
    filters?: Record<string, unknown>
    started_at: string
  }>
  stats: {
    details?: { total_completed?: number }
    save?: { total_completed?: number }
    errors?: { detail_errors?: number; save_errors?: number }
  }
  queues: {
    search: { queue: unknown[]; processing: unknown[] }
    details: { queue: unknown[]; processing: unknown[] }
    save: { queue: unknown[]; processing: unknown[] }
  }
}

// ==================
// Initial Pipeline Stages
// ==================

const initialPipelineStages: Record<string, PipelineStage> = {
  search: {
    name: "Search",
    status: "idle",
    queueSize: 0,
    processed: 0,
    errors: 0,
    workers: 1,
  },
  details: {
    name: "Fetch Details",
    status: "idle",
    queueSize: 0,
    processed: 0,
    errors: 0,
    workers: 1,
  },
  save: {
    name: "Save to DB",
    status: "idle",
    queueSize: 0,
    processed: 0,
    errors: 0,
    workers: 2,
  },
}

// ==================
// Initial Stats
// ==================

const initialStats: ScrapeStats = {
  jobs_found: 0,
  jobs_scraped: 0,
  jobs_saved: 0,
  errors: 0,
  elapsed_seconds: 0,
  requests_per_second: 0,
  success_rate: 0,
  queue_size: 0,
}

// ==================
// Store Creation
// ==================

export const useScraperStore = create<ScraperState>()(
  persist(
    (set, get) => ({
      // Initial state
      connected: false,
      connecting: false,
      reconnectAttempts: 0,

      scraping: false,
      currentQuery: "",
      currentLimit: 20,
      currentFilters: {},
      startTime: null,
      elapsedSeconds: 0,

      stats: { ...initialStats },

      discoveredJobs: [],
      fetchedJobs: [],
      savedJobs: [],
      selectedJobIds: new Set(),
      loadingJobs: true,

      pipelineStages: { ...initialPipelineStages },
      pipelinePaused: false,

      filters: { ...defaultFilters },
      searchHistory: [],

      theme: "dark",
      sidebarOpen: true,
      jobViewMode: "cards",
      selectedJob: null,
      showDeleteConfirm: false,
      deleteTarget: null,

      activityEvents: [],
      logs: [],
      debugMessages: [],
      autoScrollLogs: true,

      // Connection actions
      setConnected: (connected) => set({ connected, connecting: false }),
      setConnecting: (connecting) => set({ connecting }),
      incrementReconnectAttempts: () =>
        set((state) => ({ reconnectAttempts: state.reconnectAttempts + 1 })),
      resetReconnectAttempts: () => set({ reconnectAttempts: 0 }),

      // Scraping actions
      startScraping: (query, limit, filters = {}) =>
        set({
          scraping: true,
          currentQuery: query,
          currentLimit: limit,
          currentFilters: filters,
          startTime: Date.now(),
          elapsedSeconds: 0,
          stats: { ...initialStats },
          discoveredJobs: [],
          fetchedJobs: [],
          pipelineStages: { ...initialPipelineStages },
        }),

      stopScraping: () =>
        set({
          scraping: false,
          startTime: null,
          currentQuery: "",
          currentFilters: {},
          elapsedSeconds: 0,
          stats: { ...initialStats },
        }),

      updateElapsedTime: () => {
        const { startTime } = get()
        if (startTime) {
          set({ elapsedSeconds: Math.floor((Date.now() - startTime) / 1000) })
        }
      },

      // Stats actions
      updateStats: (stats) =>
        set((state) => ({
          stats: { ...state.stats, ...stats },
        })),

      resetStats: () => set({ stats: { ...initialStats } }),

      // Job actions (with deduplication)
      addDiscoveredJob: (job) =>
        set((state) => {
          // Skip if job already exists
          if (state.discoveredJobs.some(j => j.id === job.id)) {
            return state
          }
          // Limit to 100 jobs in memory for performance
          const jobs = [job, ...state.discoveredJobs].slice(0, 100)
          return {
            discoveredJobs: jobs,
            stats: { ...state.stats, jobs_found: state.stats.jobs_found + 1 },
          }
        }),

      addFetchedJob: (job) =>
        set((state) => {
          // Skip if job already exists
          if (state.fetchedJobs.some(j => j.id === job.id)) {
            return state
          }
          const jobs = [job, ...state.fetchedJobs].slice(0, 100)
          return {
            fetchedJobs: jobs,
            stats: { ...state.stats, jobs_scraped: state.stats.jobs_scraped + 1 },
          }
        }),

      addSavedJob: (job) =>
        set((state) => {
          // Skip if job already exists
          if (state.savedJobs.some(j => j.id === job.id)) {
            return state
          }
          return {
            savedJobs: [job, ...state.savedJobs],
            stats: { ...state.stats, jobs_saved: state.stats.jobs_saved + 1 },
          }
        }),

      setSavedJobs: (jobs) => set({ savedJobs: jobs }),

      setLoadingJobs: (loading) => set({ loadingJobs: loading }),

      clearJobs: () =>
        set({
          discoveredJobs: [],
          fetchedJobs: [],
          savedJobs: [],
          selectedJobIds: new Set(),
        }),

      toggleJobSelection: (jobId) =>
        set((state) => {
          const newSelection = new Set(state.selectedJobIds)
          if (newSelection.has(jobId)) {
            newSelection.delete(jobId)
          } else {
            newSelection.add(jobId)
          }
          return { selectedJobIds: newSelection }
        }),

      selectAllJobs: (jobIds) =>
        set({ selectedJobIds: new Set(jobIds) }),

      clearJobSelection: () => set({ selectedJobIds: new Set() }),

      removeJob: (jobId) =>
        set((state) => ({
          savedJobs: state.savedJobs.filter((j) => j.id !== jobId),
          selectedJobIds: new Set(
            Array.from(state.selectedJobIds).filter((id) => id !== jobId)
          ),
        })),

      removeSelectedJobs: () =>
        set((state) => ({
          savedJobs: state.savedJobs.filter(
            (j) => !state.selectedJobIds.has(j.id)
          ),
          selectedJobIds: new Set(),
        })),

      // Pipeline actions
      updatePipelineStage: (stageName, update) =>
        set((state) => ({
          pipelineStages: {
            ...state.pipelineStages,
            [stageName]: {
              ...state.pipelineStages[stageName],
              ...update,
            },
          },
        })),

      setPipelinePaused: (paused) => set({ pipelinePaused: paused }),

      resetPipeline: () =>
        set({ pipelineStages: { ...initialPipelineStages } }),

      // Filter actions
      setFilters: (filters) =>
        set((state) => ({
          filters: { ...state.filters, ...filters },
        })),

      resetFilters: () => set({ filters: { ...defaultFilters } }),

      addSearchHistory: (query, resultCount) =>
        set((state) => {
          const newItem: SearchHistoryItem = {
            query,
            timestamp: new Date().toISOString(),
            resultCount,
          }
          // Remove duplicates and limit to 10 items
          const filtered = state.searchHistory.filter(
            (item) => item.query.toLowerCase() !== query.toLowerCase()
          )
          return {
            searchHistory: [newItem, ...filtered].slice(0, 10),
          }
        }),

      clearSearchHistory: () => set({ searchHistory: [] }),

      // UI actions
      setTheme: (theme) => set({ theme }),
      toggleTheme: () =>
        set((state) => ({
          theme: state.theme === "dark" ? "light" : "dark",
        })),
      setSidebarOpen: (open) => set({ sidebarOpen: open }),
      setJobViewMode: (mode) => set({ jobViewMode: mode }),
      setSelectedJob: (job) => set({ selectedJob: job }),
      setShowDeleteConfirm: (show, target) =>
        set({ showDeleteConfirm: show, deleteTarget: target }),

      // Feed actions
      addActivityEvent: (event) =>
        set((state) => {
          const newEvent: ActivityEvent = {
            ...event,
            id: generateId(),
          }
          // Limit to 100 events
          return {
            activityEvents: [newEvent, ...state.activityEvents].slice(0, 100),
          }
        }),

      clearActivityEvents: () => set({ activityEvents: [] }),

      addLog: (log) =>
        set((state) => {
          const newLog: LogEntry = {
            ...log,
            id: generateId(),
          }
          // Limit to 500 logs
          return {
            logs: [...state.logs, newLog].slice(-200),
          }
        }),

      clearLogs: () => set({ logs: [] }),

      addDebugMessage: (msg) =>
        set((state) => {
          const newMsg: DebugMessage = {
            ...msg,
            id: generateId(),
          }
          // Limit to 500 messages
          return {
            debugMessages: [...state.debugMessages, newMsg].slice(-100),
          }
        }),

      clearDebugMessages: () => set({ debugMessages: [] }),

      setAutoScrollLogs: (autoScroll) => set({ autoScrollLogs: autoScroll }),

      // State sync for page reload/reconnect
      syncState: (state) => {
        const activeScrapesArray = Object.entries(state.active_scrapes || {})
        const hasActiveScrape = activeScrapesArray.length > 0

        if (!hasActiveScrape) {
          // No active scrape - reset everything to clean state
          set({
            scraping: false,
            currentQuery: "",
            currentFilters: {},
            startTime: null,
            elapsedSeconds: 0,
            stats: { ...initialStats },
            pipelineStages: { ...initialPipelineStages },
          })
          return
        }

        // Get the first (usually only) active scrape
        const [, scrapeInfo] = activeScrapesArray[0]

        // Determine pipeline stage statuses based on queues
        const getStageStatus = (queueData: { queue: unknown[]; processing: unknown[] }): StageStatus => {
          if (queueData.processing.length > 0) return "active"
          if (queueData.queue.length > 0) return "active" // Items waiting are also "active"
          return "idle"
        }

        // Only use per-scrape data from scrapeInfo, NOT cumulative backend stats
        // jobs_scraped will be approximated as saved + errors (jobs that passed through details)
        const jobsScraped = (scrapeInfo.saved || 0) + (scrapeInfo.errors || 0)

        // Convert backend filters to frontend FilterState format
        const syncedFilters: Partial<FilterState> = {}
        if (scrapeInfo.filters) {
          if (scrapeInfo.filters.location) syncedFilters.location = String(scrapeInfo.filters.location)
          if (scrapeInfo.filters.radius) syncedFilters.radius = Number(scrapeInfo.filters.radius)
          if (scrapeInfo.filters.workType) syncedFilters.workType = String(scrapeInfo.filters.workType) as FilterState["workType"]
          if (Array.isArray(scrapeInfo.filters.employmentTypes)) syncedFilters.employmentTypes = scrapeInfo.filters.employmentTypes as FilterState["employmentTypes"]
          if (scrapeInfo.filters.minSalary) syncedFilters.minSalary = Number(scrapeInfo.filters.minSalary)
          if (scrapeInfo.filters.maxSalary) syncedFilters.maxSalary = Number(scrapeInfo.filters.maxSalary)
          if (scrapeInfo.filters.postedDate) syncedFilters.postedDate = String(scrapeInfo.filters.postedDate) as FilterState["postedDate"]
        }

        set({
          scraping: state.running && hasActiveScrape,
          currentQuery: scrapeInfo.query || "",
          currentFilters: syncedFilters,
          startTime: scrapeInfo.started_at ? new Date(scrapeInfo.started_at).getTime() : Date.now(),
          pipelinePaused: state.paused,
          stats: {
            jobs_found: scrapeInfo.expected || 0,
            jobs_scraped: jobsScraped,
            jobs_saved: scrapeInfo.saved || 0,
            errors: scrapeInfo.errors || 0,
            elapsed_seconds: 0,
            requests_per_second: 0,
            success_rate: 0,
            queue_size: (state.queues?.details?.queue?.length || 0) + (state.queues?.save?.queue?.length || 0),
          },
          pipelineStages: {
            search: {
              name: "Search",
              status: getStageStatus(state.queues?.search || { queue: [], processing: [] }),
              queueSize: state.queues?.search?.queue?.length || 0,
              processed: scrapeInfo.expected || 0,
              errors: 0,
              workers: 1,
            },
            details: {
              name: "Fetch Details",
              status: getStageStatus(state.queues?.details || { queue: [], processing: [] }),
              queueSize: state.queues?.details?.queue?.length || 0,
              processed: jobsScraped,
              errors: 0,
              workers: 1,
            },
            save: {
              name: "Save to DB",
              status: getStageStatus(state.queues?.save || { queue: [], processing: [] }),
              queueSize: state.queues?.save?.queue?.length || 0,
              processed: scrapeInfo.saved || 0,
              errors: scrapeInfo.errors || 0,
              workers: 2,
            },
          },
        })
      },
    }),
    {
      name: "dice-scraper-storage",
      partialize: (state) => ({
        // Only persist these fields
        theme: state.theme,
        filters: state.filters,
        searchHistory: state.searchHistory,
        jobViewMode: state.jobViewMode,
        autoScrollLogs: state.autoScrollLogs,
      }),
    }
  )
)

// ==================
// Selector Hooks
// ==================

export const useConnection = () =>
  useScraperStore(
    useShallow((state) => ({
      connected: state.connected,
      connecting: state.connecting,
      reconnectAttempts: state.reconnectAttempts,
    }))
  )

export const useScraping = () =>
  useScraperStore(
    useShallow((state) => ({
      scraping: state.scraping,
      currentQuery: state.currentQuery,
      currentLimit: state.currentLimit,
      currentFilters: state.currentFilters,
      elapsedSeconds: state.elapsedSeconds,
    }))
  )

export const useStats = () => useScraperStore((state) => state.stats)

export const useJobs = () =>
  useScraperStore(
    useShallow((state) => ({
      discoveredJobs: state.discoveredJobs,
      fetchedJobs: state.fetchedJobs,
      savedJobs: state.savedJobs,
      selectedJobIds: state.selectedJobIds,
      loadingJobs: state.loadingJobs,
    }))
  )

export const usePipeline = () =>
  useScraperStore(
    useShallow((state) => ({
      stages: state.pipelineStages,
      paused: state.pipelinePaused,
    }))
  )

export const useFilters = () =>
  useScraperStore(
    useShallow((state) => ({
      filters: state.filters,
      searchHistory: state.searchHistory,
    }))
  )

export const useUI = () =>
  useScraperStore(
    useShallow((state) => ({
      theme: state.theme,
      sidebarOpen: state.sidebarOpen,
      jobViewMode: state.jobViewMode,
      selectedJob: state.selectedJob,
      showDeleteConfirm: state.showDeleteConfirm,
      deleteTarget: state.deleteTarget,
    }))
  )

export const useFeeds = () =>
  useScraperStore(
    useShallow((state) => ({
      activityEvents: state.activityEvents,
      logs: state.logs,
      debugMessages: state.debugMessages,
      autoScrollLogs: state.autoScrollLogs,
    }))
  )
