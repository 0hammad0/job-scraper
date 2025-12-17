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
  JobSourceId,
  JobSourceConfig,
} from "@/lib/types"
import { generateId } from "@/lib/utils"

// ==================
// Active Scrape Interface
// ==================

export interface ActiveScrape {
  query: string
  filters: Partial<FilterState>
  expected: number
  scraped: number  // Jobs that completed details stage
  saved: number
  errors: number
  startedAt: string
}

// ==================
// State Interface
// ==================

interface ScraperState {
  // Connection
  connected: boolean
  connecting: boolean
  reconnectAttempts: number

  // Sources
  availableSources: JobSourceConfig[]
  selectedSource: JobSourceId
  sourcesLoading: boolean

  // Scraping (multiple concurrent scrapes)
  activeScrapes: Record<string, ActiveScrape>  // keyed by item_id
  scraping: boolean  // true if any active scrapes exist
  currentQuery: string  // first active scrape's query (for backwards compat)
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

  // Source actions
  setAvailableSources: (sources: JobSourceConfig[]) => void
  setSelectedSource: (source: JobSourceId) => void
  setSourcesLoading: (loading: boolean) => void

  startScraping: (query: string, limit: number, filters?: Partial<FilterState>) => void
  stopScraping: (itemId?: string) => void  // Optional: stop specific scrape
  updateElapsedTime: () => void
  addActiveScrape: (itemId: string, scrape: ActiveScrape) => void
  removeActiveScrape: (itemId: string) => void
  updateActiveScrape: (itemId: string, update: Partial<ActiveScrape>) => void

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
    scraped?: number  // Jobs that completed details stage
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

      // Sources
      availableSources: [],
      selectedSource: "dice" as JobSourceId,
      sourcesLoading: false,

      activeScrapes: {},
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

      // Source actions
      setAvailableSources: (sources) => set({ availableSources: sources }),
      setSelectedSource: (source) => set({ selectedSource: source }),
      setSourcesLoading: (loading) => set({ sourcesLoading: loading }),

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

      stopScraping: (itemId?: string) =>
        set((state) => {
          if (itemId) {
            // Stop specific scrape
            const { [itemId]: removed, ...rest } = state.activeScrapes
            const scrapeIds = Object.keys(rest)
            const firstScrape = scrapeIds.length > 0 ? rest[scrapeIds[0]] : null
            return {
              activeScrapes: rest,
              scraping: scrapeIds.length > 0,
              currentQuery: firstScrape?.query || "",
              currentFilters: firstScrape?.filters || {},
              startTime: firstScrape ? new Date(firstScrape.startedAt).getTime() : null,
            }
          }
          // Stop all scrapes
          return {
            activeScrapes: {},
            scraping: false,
            startTime: null,
            currentQuery: "",
            currentFilters: {},
            elapsedSeconds: 0,
            stats: { ...initialStats },
          }
        }),

      updateElapsedTime: () => {
        const { startTime } = get()
        if (startTime) {
          set({ elapsedSeconds: Math.floor((Date.now() - startTime) / 1000) })
        }
      },

      addActiveScrape: (itemId, scrape) =>
        set((state) => {
          const newActiveScrapes = { ...state.activeScrapes, [itemId]: scrape }
          const scrapeIds = Object.keys(newActiveScrapes)
          const firstScrape = newActiveScrapes[scrapeIds[0]]
          return {
            activeScrapes: newActiveScrapes,
            scraping: true,
            currentQuery: firstScrape.query,
            currentFilters: firstScrape.filters,
            startTime: new Date(firstScrape.startedAt).getTime(),
          }
        }),

      removeActiveScrape: (itemId) =>
        set((state) => {
          const { [itemId]: removed, ...rest } = state.activeScrapes
          const scrapeIds = Object.keys(rest)
          const hasRemaining = scrapeIds.length > 0
          const firstScrape = hasRemaining ? rest[scrapeIds[0]] : null
          return {
            activeScrapes: rest,
            scraping: hasRemaining,
            currentQuery: firstScrape?.query || "",
            currentFilters: firstScrape?.filters || {},
            startTime: firstScrape ? new Date(firstScrape.startedAt).getTime() : null,
          }
        }),

      updateActiveScrape: (itemId, update) =>
        set((state) => {
          if (!state.activeScrapes[itemId]) return state
          const updatedScrape = { ...state.activeScrapes[itemId], ...update }
          const allScrapes = { ...state.activeScrapes, [itemId]: updatedScrape }
          const scrapeValues = Object.values(allScrapes)
          return {
            activeScrapes: allScrapes,
            // Update aggregate stats from all active scrapes
            stats: {
              ...state.stats,
              jobs_found: scrapeValues.reduce((sum, s) => sum + s.expected, 0),
              jobs_scraped: scrapeValues.reduce((sum, s) => sum + s.scraped, 0),
              jobs_saved: scrapeValues.reduce((sum, s) => sum + s.saved, 0),
              errors: scrapeValues.reduce((sum, s) => sum + s.errors, 0),
            },
          }
        }),

      // Stats actions
      updateStats: (stats) =>
        set((state) => ({
          stats: { ...state.stats, ...stats },
        })),

      resetStats: () => set({ stats: { ...initialStats } }),

      // Job actions (with deduplication)
      // NOTE: These do NOT modify stats - stats come from activeScrapes aggregates
      // during active scraping, set via updateActiveScrape
      addDiscoveredJob: (job) =>
        set((state) => {
          // Skip if job already exists (by id) or no valid id
          if (!job.id || state.discoveredJobs.some(j => j.id === job.id)) {
            return state
          }
          // Limit to 100 jobs in memory for performance
          const jobs = [job, ...state.discoveredJobs].slice(0, 100)
          return { discoveredJobs: jobs }
        }),

      addFetchedJob: (job) =>
        set((state) => {
          // Skip if job already exists (by id) or no valid id
          if (!job.id || state.fetchedJobs.some(j => j.id === job.id)) {
            return state
          }
          const jobs = [job, ...state.fetchedJobs].slice(0, 100)
          return { fetchedJobs: jobs }
        }),

      addSavedJob: (job) =>
        set((state) => {
          // Skip if job already exists (by id) or no valid id
          if (!job.id || state.savedJobs.some(j => j.id === job.id)) {
            return state
          }
          return { savedJobs: [job, ...state.savedJobs] }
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
        const activeScrapesEntries = Object.entries(state.active_scrapes || {})
        const hasActiveScrapes = activeScrapesEntries.length > 0

        if (!hasActiveScrapes) {
          // No active scrapes - reset everything to clean state
          set({
            activeScrapes: {},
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

        // Convert backend active_scrapes to frontend format
        const convertFilters = (filters?: Record<string, unknown>): Partial<FilterState> => {
          if (!filters) return {}
          const result: Partial<FilterState> = {}
          if (filters.location) result.location = String(filters.location)
          if (filters.radius) result.radius = Number(filters.radius)
          if (filters.workType) result.workType = String(filters.workType) as FilterState["workType"]
          if (Array.isArray(filters.employmentTypes)) result.employmentTypes = filters.employmentTypes as FilterState["employmentTypes"]
          if (filters.minSalary) result.minSalary = Number(filters.minSalary)
          if (filters.maxSalary) result.maxSalary = Number(filters.maxSalary)
          if (filters.postedDate) result.postedDate = String(filters.postedDate) as FilterState["postedDate"]
          return result
        }

        const activeScrapes: Record<string, ActiveScrape> = {}
        for (const [id, scrape] of activeScrapesEntries) {
          // Calculate scraped: use provided value, or fall back to saved + errors (jobs through details stage)
          const scrapedCount = scrape.scraped ?? (scrape.saved + scrape.errors)
          activeScrapes[id] = {
            query: scrape.query || "",
            filters: convertFilters(scrape.filters),
            expected: scrape.expected || 0,
            scraped: scrapedCount,
            saved: scrape.saved || 0,
            errors: scrape.errors || 0,
            startedAt: scrape.started_at || new Date().toISOString(),
          }
        }

        // Get the first active scrape for backwards compat (currentQuery, etc.)
        const firstScrapeId = activeScrapesEntries[0][0]
        const firstScrape = activeScrapes[firstScrapeId]

        // Aggregate stats across all active scrapes
        const totalExpected = Object.values(activeScrapes).reduce((sum, s) => sum + s.expected, 0)
        const totalScraped = Object.values(activeScrapes).reduce((sum, s) => sum + s.scraped, 0)
        const totalSaved = Object.values(activeScrapes).reduce((sum, s) => sum + s.saved, 0)
        const totalErrors = Object.values(activeScrapes).reduce((sum, s) => sum + s.errors, 0)

        // Determine pipeline stage statuses based on queues
        const getStageStatus = (queueData: { queue: unknown[]; processing: unknown[] }): StageStatus => {
          if (queueData.processing.length > 0) return "active"
          if (queueData.queue.length > 0) return "active"
          return "idle"
        }

        set({
          activeScrapes,
          scraping: state.running && hasActiveScrapes,
          currentQuery: firstScrape.query,
          currentFilters: firstScrape.filters,
          startTime: new Date(firstScrape.startedAt).getTime(),
          pipelinePaused: state.paused,
          stats: {
            jobs_found: totalExpected,
            jobs_scraped: totalScraped,
            jobs_saved: totalSaved,
            errors: totalErrors,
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
              processed: totalExpected,
              errors: 0,
              workers: 1,
            },
            details: {
              name: "Fetch Details",
              status: getStageStatus(state.queues?.details || { queue: [], processing: [] }),
              queueSize: state.queues?.details?.queue?.length || 0,
              processed: totalScraped,
              errors: 0,
              workers: 1,
            },
            save: {
              name: "Save to DB",
              status: getStageStatus(state.queues?.save || { queue: [], processing: [] }),
              queueSize: state.queues?.save?.queue?.length || 0,
              processed: totalSaved,
              errors: totalErrors,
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
        selectedSource: state.selectedSource,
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

export const useActiveScrapes = () =>
  useScraperStore(
    useShallow((state) => ({
      activeScrapes: state.activeScrapes,
      scraping: state.scraping,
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

export const useSources = () =>
  useScraperStore(
    useShallow((state) => ({
      availableSources: state.availableSources,
      selectedSource: state.selectedSource,
      sourcesLoading: state.sourcesLoading,
    }))
  )
