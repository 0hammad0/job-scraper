"use client"

import { useEffect, useRef, useCallback } from "react"
import { useScraperStore } from "@/stores/scraper-store"
import type {
  OutgoingWSMessage,
  JobSummary,
  JobDetail,
  StageStatus,
  JobSourceId,
} from "@/lib/types"

const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws"
const MAX_RECONNECT_ATTEMPTS = 10
const RECONNECT_DELAY = 3000
const PING_INTERVAL = 30000

// Deduplication tracking: job_id -> scrape_id mapping for processed jobs
// This prevents counting the same job twice if events are received multiple times
const processedScrapedJobs = new Map<string, Set<string>>()  // scrape_id -> Set of job_ids
const processedSavedJobs = new Map<string, Set<string>>()    // scrape_id -> Set of job_ids

function hasProcessedScraped(scrapeId: string, jobId: string): boolean {
  const set = processedScrapedJobs.get(scrapeId)
  return set ? set.has(jobId) : false
}

function markProcessedScraped(scrapeId: string, jobId: string): void {
  if (!processedScrapedJobs.has(scrapeId)) {
    processedScrapedJobs.set(scrapeId, new Set())
  }
  processedScrapedJobs.get(scrapeId)!.add(jobId)
}

function hasProcessedSaved(scrapeId: string, jobId: string): boolean {
  const set = processedSavedJobs.get(scrapeId)
  return set ? set.has(jobId) : false
}

function markProcessedSaved(scrapeId: string, jobId: string): void {
  if (!processedSavedJobs.has(scrapeId)) {
    processedSavedJobs.set(scrapeId, new Set())
  }
  processedSavedJobs.get(scrapeId)!.add(jobId)
}

function clearProcessedForScrape(scrapeId: string): void {
  processedScrapedJobs.delete(scrapeId)
  processedSavedJobs.delete(scrapeId)
}

// Throttle helper - limits how often a function can be called
function throttle<T extends (...args: unknown[]) => void>(fn: T, delay: number): T {
  let lastCall = 0
  return ((...args: unknown[]) => {
    const now = Date.now()
    if (now - lastCall >= delay) {
      lastCall = now
      fn(...args)
    }
  }) as T
}

export function useWebSocket() {
  const wsRef = useRef<WebSocket | null>(null)
  const pingIntervalRef = useRef<NodeJS.Timeout | null>(null)
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null)
  const timerIntervalRef = useRef<NodeJS.Timeout | null>(null)

  const {
    connected,
    connecting,
    reconnectAttempts,
    scraping,
    setConnected,
    setConnecting,
    incrementReconnectAttempts,
    resetReconnectAttempts,
    startScraping,
    stopScraping,
    updateElapsedTime,
    updateStats,
    addDiscoveredJob,
    addFetchedJob,
    addSavedJob,
    updatePipelineStage,
    resetPipeline,
    addActivityEvent,
    addLog,
    addDebugMessage,
    addSearchHistory,
    syncState,
    addActiveScrape,
    removeActiveScrape,
    updateActiveScrape,
  } = useScraperStore()

  // Log a debug message (skip frequent/noisy events)
  const logDebug = useCallback(
    (direction: "in" | "out" | "error", type: string, data: unknown) => {
      // Skip noisy events to reduce UI lag
      const skipTypes = ["pong", "ping", "pipeline_stats", "search_progress"]
      if (skipTypes.includes(type) && direction !== "error") {
        return
      }
      addDebugMessage({
        direction,
        type,
        data,
        timestamp: new Date().toISOString(),
      })
    },
    [addDebugMessage]
  )

  // Handle incoming WebSocket messages
  const handleMessage = useCallback(
    (event: MessageEvent) => {
      try {
        const message = JSON.parse(event.data)
        const { type, data } = message

        // Log all incoming messages to debug console
        logDebug("in", type, data)

        switch (type) {
          // Connection events
          case "pong":
            // Heartbeat response
            break

          case "system_status":
            // System status including database connection
            if (data.database_connected === false) {
              addActivityEvent({
                type: "warning",
                message: "Database not connected - jobs will not be saved!",
                timestamp: new Date().toISOString(),
              })
            } else {
              addActivityEvent({
                type: "success",
                message: "Database connected",
                timestamp: new Date().toISOString(),
              })
            }
            break

          case "state_sync":
            // Sync state from backend on reconnect/page reload
            syncState(data)
            // If there's an active scrape, start the elapsed time timer
            if (data.active_scrapes && Object.keys(data.active_scrapes).length > 0) {
              // Clear any existing timer
              if (timerIntervalRef.current) {
                clearInterval(timerIntervalRef.current)
              }
              // Start elapsed time timer
              timerIntervalRef.current = setInterval(() => {
                updateElapsedTime()
              }, 1000)
              // Update elapsed time immediately
              updateElapsedTime()

              addActivityEvent({
                type: "info",
                message: "Reconnected to active scrape",
                timestamp: new Date().toISOString(),
              })
            }
            break

          case "browser_ready":
            addActivityEvent({
              type: "info",
              message: `Browser ready: ${data.engine}`,
              timestamp: data.timestamp,
            })
            break

          case "pipeline_started":
          case "pipeline_resumed":
            addActivityEvent({
              type: "info",
              message: "Pipeline started",
              timestamp: new Date().toISOString(),
            })
            break

          case "pipeline_paused":
            addActivityEvent({
              type: "warning",
              message: "Pipeline paused",
              timestamp: new Date().toISOString(),
            })
            break

          // Search events
          case "search_item_queued":
            {
              // Handle both formats:
              // - WebSocket format: { item_id: "...", query: "...", limit: ... }
              // - base.py format: { item: { id: "...", data: { query: "...", limit: ... } } }
              const itemId = data?.item_id || data?.item?.id
              const query = data?.query || data?.item?.data?.query || ""
              const limit = data?.limit ?? data?.item?.data?.limit ?? "default"
              const source = data?.source || "dice"

              console.log("[search_item_queued] itemId:", itemId, "query:", query, "source:", source)

              // Add this scrape to activeScrapes tracking
              if (itemId) {
                addActiveScrape(itemId, {
                  query: query,
                  filters: {},
                  expected: 0,  // Will be updated incrementally as jobs are found
                  scraped: 0,   // Updated when details complete
                  saved: 0,
                  errors: 0,
                  startedAt: new Date().toISOString(),
                })
              } else {
                console.warn("[search_item_queued] No itemId found in data:", data)
              }

              // Set search stage to active immediately
              updatePipelineStage("search", { status: "active" as StageStatus })

              addActivityEvent({
                type: "info",
                message: `Search queued: "${query}" on ${source} (limit: ${limit})`,
                timestamp: new Date().toISOString(),
              })
            }
            break

          case "search_progress":
            // Always set search stage to active during progress
            updatePipelineStage("search", { status: "active" as StageStatus })

            // Add activity events for different phases
            if (data.phase === "init" || data.phase === "browser_ready") {
              addActivityEvent({
                type: "info",
                message: data.message || `Initializing search...`,
                timestamp: data.timestamp || new Date().toISOString(),
              })
            } else if (data.phase === "searching" && data.message) {
              // Only log significant searching events to avoid spam
              if (data.current && data.total) {
                addActivityEvent({
                  type: "info",
                  message: data.message,
                  timestamp: data.timestamp || new Date().toISOString(),
                })
              }
            } else if (data.phase === "complete") {
              // When search completes, update the expected count for this scrape
              const itemId = data.item_id
              const jobsFound = data.jobs_found || 0
              if (itemId && jobsFound > 0) {
                updateActiveScrape(itemId, { expected: jobsFound })
              }
              // Update search stage to complete
              updatePipelineStage("search", {
                status: "complete" as StageStatus,
                processed: jobsFound,
              })
              addActivityEvent({
                type: "success",
                message: data.message || `Search complete: ${jobsFound} jobs found`,
                timestamp: data.timestamp || new Date().toISOString(),
              })
            }
            break

          case "scrape_started":
            updatePipelineStage("search", { status: "active" as StageStatus })
            addActivityEvent({
              type: "info",
              message: `Scraping started: "${data.query}"`,
              timestamp: data.timestamp,
            })
            break

          // Stage events
          case "stage_start":
            {
              const stageMap: Record<string, string> = {
                browser_init: "search",
                search: "search",
                queue: "details",
                fetch_details: "details",
                save: "save",
              }
              const stageName = stageMap[data.stage] || data.stage
              updatePipelineStage(stageName, { status: "active" as StageStatus })
              addActivityEvent({
                type: "info",
                message: data.message || `Stage started: ${data.stage}`,
                timestamp: data.timestamp,
              })
            }
            break

          case "stage_complete":
            {
              const stageMap: Record<string, string> = {
                browser_init: "search",
                search: "search",
                queue: "details",
                fetch_details: "details",
                save: "save",
              }
              const stageName = stageMap[data.stage] || data.stage
              updatePipelineStage(stageName, {
                status: "complete" as StageStatus,
                processed: data.jobs_found || data.jobs_processed || data.jobs_saved || 0,
              })
              addActivityEvent({
                type: "success",
                message: `Stage complete: ${data.stage}`,
                timestamp: data.timestamp,
              })
            }
            break

          case "stage_skipped":
            addActivityEvent({
              type: "info",
              message: `Stage skipped: ${data.stage} - ${data.reason}`,
              timestamp: data.timestamp,
            })
            break

          // Job discovery events
          case "search_job_found":
            {
              const job: JobSummary = {
                id: data.job.id,
                title: data.job.title || "Unknown",
                company_name: data.job.company || "Unknown",
                location: { display: data.job.location, country: "US" },
                salary: data.job.salary ? { display: data.job.salary, currency: "USD" } : undefined,
                detail_url: data.job.detail_url || "",
                workplace_types: [],
                is_remote: false,
                easy_apply: false,
                is_featured: false,
                source: (data.job.source || data.source || "dice") as JobSourceId,
              }
              addDiscoveredJob(job)

              // Update expected count for this scrape (incremental real-time update)
              const searchItemId = data.item_id
              if (searchItemId) {
                const currentScrape = useScraperStore.getState().activeScrapes[searchItemId]
                if (currentScrape) {
                  updateActiveScrape(searchItemId, { expected: currentScrape.expected + 1 })
                }
              }

              // Update pipeline stage status and queue
              updatePipelineStage("search", {
                status: "active" as StageStatus,
                processed: data.total_found || useScraperStore.getState().stats.jobs_found,
              })
            }
            break

          case "search_error":
          case "search_item_failed":
            {
              // Update active scrape error count
              const searchErrorItemId = data.item_id || data.search_item_id
              if (searchErrorItemId) {
                const searchErrorScrape = useScraperStore.getState().activeScrapes[searchErrorItemId]
                if (searchErrorScrape) {
                  updateActiveScrape(searchErrorItemId, {
                    errors: searchErrorScrape.errors + 1,
                  })
                }
              }
              addActivityEvent({
                type: "error",
                message: `Search failed: ${data.error}`,
                timestamp: data.timestamp,
              })
            }
            break

          // Job fetch events
          case "detail_fetch_start":
            updatePipelineStage("details", {
              status: "active" as StageStatus,
            })
            break

          case "detail_fetch_complete":
            {
              const jobData = data.result
              if (jobData) {
                const job: JobDetail = {
                  id: jobData.id || jobData.job_id,
                  title: jobData.title || "Unknown",
                  company_name: jobData.company_name || jobData.company || "Unknown",
                  location: {
                    display: jobData.location?.display || jobData.location,
                    country: "US"
                  },
                  salary: jobData.salary ? {
                    display: jobData.salary.display || jobData.salary,
                    currency: "USD"
                  } : undefined,
                  detail_url: jobData.detail_url || "",
                  description: jobData.description || "",
                  skills: jobData.skills || [],
                  requirements: [],
                  benefits: [],
                  workplace_types: [],
                  is_remote: jobData.is_remote || false,
                  easy_apply: false,
                  is_featured: false,
                  scraped_at: data.timestamp,
                  source: (jobData.source || data.source || "dice") as JobSourceId,
                }
                addFetchedJob(job)
                // Add log entry
                addLog({
                  level: "INFO",
                  message: `Fetched: ${job.title} at ${job.company_name}`,
                  timestamp: new Date().toISOString(),
                  module: "details",
                })
              }

              // Update active scrape's scraped count (search_item_id links job to its scrape)
              // Use job_id to deduplicate - don't count same job twice
              const detailSearchItemId = data.search_item_id
              const detailJobId = data.job_id || data.item_id || jobData?.id || jobData?.job_id
              if (detailSearchItemId) {
                // Skip if we've already processed this job (only if we have a job_id to track)
                const shouldCount = !detailJobId || !hasProcessedScraped(detailSearchItemId, detailJobId)
                if (shouldCount) {
                  if (detailJobId) {
                    markProcessedScraped(detailSearchItemId, detailJobId)
                  }
                  const detailScrape = useScraperStore.getState().activeScrapes[detailSearchItemId]
                  if (detailScrape) {
                    updateActiveScrape(detailSearchItemId, {
                      scraped: detailScrape.scraped + 1,
                    })
                  }
                }
              }

              // Update pipeline stage status with real-time processed count
              const currentScrapedCount = useScraperStore.getState().stats.jobs_scraped
              updatePipelineStage("details", {
                status: "active" as StageStatus,
                processed: currentScrapedCount,
              })
              // Trigger save stage activity
              updatePipelineStage("save", { status: "active" as StageStatus })
            }
            break

          case "details_item_failed":
            {
              // Update active scrape error count
              const detailErrorItemId = data.search_item_id
              if (detailErrorItemId) {
                const detailErrorScrape = useScraperStore.getState().activeScrapes[detailErrorItemId]
                if (detailErrorScrape) {
                  updateActiveScrape(detailErrorItemId, {
                    errors: detailErrorScrape.errors + 1,
                  })
                }
              }
              addActivityEvent({
                type: "error",
                message: `Failed to fetch details: ${data.error}`,
                timestamp: data.timestamp,
              })
            }
            break

          // Save events
          case "save_item_processing":
            updatePipelineStage("save", { status: "active" as StageStatus })
            break

          case "save_complete":
            {
              const jobData = data.job || data.result
              if (jobData) {
                // Transform to JobDetail format (handle backend variations)
                const job: JobDetail = {
                  id: jobData.id || jobData.job_id,
                  title: jobData.title || "Unknown",
                  company_name: jobData.company_name || jobData.company || "Unknown",
                  location: {
                    display: jobData.location?.display || jobData.location || "",
                    country: "US"
                  },
                  salary: jobData.salary ? {
                    display: jobData.salary.display || jobData.salary,
                    currency: "USD"
                  } : undefined,
                  detail_url: jobData.detail_url || "",
                  description: jobData.description || "",
                  skills: jobData.skills || [],
                  requirements: [],
                  benefits: [],
                  workplace_types: [],
                  is_remote: jobData.is_remote || false,
                  easy_apply: false,
                  is_featured: false,
                  scraped_at: jobData.scraped_at || new Date().toISOString(),
                  source: (jobData.source || data.source || "dice") as JobSourceId,
                }
                addSavedJob(job)
                // Add log entry
                addLog({
                  level: "INFO",
                  message: `Saved: ${job.title} at ${job.company_name}`,
                  timestamp: new Date().toISOString(),
                  module: "save",
                })
              }

              // Update active scrape progress (search_item_id links job to its scrape)
              // Use job_id to deduplicate - don't count same job twice
              const searchItemId = data.search_item_id
              const saveJobId = data.job_id || data.item_id || jobData?.id || jobData?.job_id
              if (searchItemId) {
                // Skip if we've already processed this job (only if we have a job_id to track)
                const shouldCount = !saveJobId || !hasProcessedSaved(searchItemId, saveJobId)
                if (shouldCount) {
                  if (saveJobId) {
                    markProcessedSaved(searchItemId, saveJobId)
                  }
                  const currentScrape = useScraperStore.getState().activeScrapes[searchItemId]
                  if (currentScrape) {
                    updateActiveScrape(searchItemId, {
                      saved: currentScrape.saved + 1,
                    })
                  }
                }
              }

              // Update pipeline stage status with real-time processed count
              const currentSavedCount = useScraperStore.getState().stats.jobs_saved
              updatePipelineStage("save", {
                status: "active" as StageStatus,
                processed: currentSavedCount,
              })
            }
            break

          case "save_skipped":
            // When DB is not configured, still track the job from fetched jobs
            addActivityEvent({
              type: "info",
              message: `Save skipped: ${data.reason || "No database"}`,
              timestamp: new Date().toISOString(),
            })
            break

          case "save_error":
            // save_error fires on each retry attempt - just log it, don't increment errors
            addActivityEvent({
              type: "warning",
              message: `Save retry needed: ${data.error}`,
              timestamp: data.timestamp,
            })
            break

          case "save_item_failed":
            {
              // Final failure after all retries exhausted - increment error count
              const errorSearchItemId = data.search_item_id
              if (errorSearchItemId) {
                const errorScrape = useScraperStore.getState().activeScrapes[errorSearchItemId]
                if (errorScrape) {
                  updateActiveScrape(errorSearchItemId, {
                    errors: errorScrape.errors + 1,
                  })
                }
              }

              addActivityEvent({
                type: "error",
                message: `Save failed permanently: ${data.error}`,
                timestamp: data.timestamp,
              })
            }
            break

          // Progress events
          case "progress":
            {
              const stageMap: Record<string, string> = {
                searching: "search",
                fetching_details: "details",
                saving: "save",
              }
              const stageName = stageMap[data.stage] || data.stage
              updatePipelineStage(stageName, {
                processed: data.current,
                queueSize: data.total - data.current,
              })
            }
            break

          // Stats events
          case "stats":
            updateStats({
              jobs_found: data.found,
              jobs_scraped: data.scraped,
              jobs_saved: data.saved,
              errors: data.errors,
              elapsed_seconds: data.elapsed,
              requests_per_second: data.rps,
              success_rate: data.success_rate,
              queue_size: data.queue_size,
            })
            break

          // Pipeline stats (sent every 2 seconds from backend)
          case "pipeline_stats":
            // Only update queue sizes if actively scraping
            // NOTE: Don't use stats.throughput - those are cumulative across all scrapes
            // Stats (jobs_found, jobs_scraped, jobs_saved) are updated by individual job events
            if (useScraperStore.getState().scraping && data.queues) {
              const totalQueueSize = (data.queues.details || 0) + (data.queues.save || 0)
              updatePipelineStage("search", { queueSize: data.queues.search || 0 })
              updatePipelineStage("details", { queueSize: data.queues.details || 0 })
              updatePipelineStage("save", { queueSize: data.queues.save || 0 })
              // Also update stats.queue_size for PipelineStats component
              updateStats({ queue_size: totalQueueSize })
            }
            break

          // Completion events
          case "scrape_complete":
            {
              // Get item_id to remove specific scrape
              const completedItemId = data.item_id
              const jobsFound = data.result?.total_found || data.jobs_found || 0
              const jobsScraped = data.result?.jobs_scraped || data.jobs_scraped || jobsFound
              const jobsSaved = data.result?.jobs_saved || data.jobs_saved || 0
              const errors = data.result?.errors || data.errors || 0
              const query = data.query || useScraperStore.getState().currentQuery

              // IMPORTANT: Update the scrape with final counts BEFORE removing
              // This ensures the UI shows correct final numbers even if save_complete
              // events arrived after scrape_complete due to race conditions
              if (completedItemId) {
                const existingScrape = useScraperStore.getState().activeScrapes[completedItemId]
                if (existingScrape) {
                  updateActiveScrape(completedItemId, {
                    expected: jobsFound,
                    scraped: jobsScraped,
                    saved: jobsSaved,
                    errors: errors,
                  })
                }
              }

              // Update stats directly with final counts from backend
              updateStats({
                jobs_found: jobsFound,
                jobs_scraped: jobsScraped,
                jobs_saved: jobsSaved,
                errors: errors,
              })

              // Update pipeline stages with final counts
              updatePipelineStage("search", { processed: jobsFound })
              updatePipelineStage("details", { processed: jobsScraped })
              updatePipelineStage("save", { processed: jobsSaved })

              // Small delay to let UI update before removing scrape
              setTimeout(() => {
                if (completedItemId) {
                  removeActiveScrape(completedItemId)
                  clearProcessedForScrape(completedItemId)
                } else {
                  const { activeScrapes } = useScraperStore.getState()
                  if (Object.keys(activeScrapes).length <= 1) {
                    stopScraping()
                  }
                }

                // Check if all scrapes are done
                const remainingScrapes = Object.keys(useScraperStore.getState().activeScrapes).length
                if (remainingScrapes === 0) {
                  updatePipelineStage("search", { status: "complete" as StageStatus })
                  updatePipelineStage("details", { status: "complete" as StageStatus })
                  updatePipelineStage("save", { status: "complete" as StageStatus })
                }
              }, 100)

              addSearchHistory(query, jobsFound)
              if (data.jobs && Array.isArray(data.jobs)) {
                data.jobs.forEach((job: JobDetail) => addSavedJob(job))
              }
              addActivityEvent({
                type: "success",
                message: `Scrape "${query}" complete! Saved ${jobsSaved} of ${jobsFound} jobs (${errors} errors)`,
                timestamp: data.completed_at || data.timestamp,
              })
            }
            break

          case "scrape_error":
            stopScraping()
            addActivityEvent({
              type: "error",
              message: `Scraping failed: ${data.error}`,
              timestamp: data.timestamp,
            })
            break

          case "scrape_stopped":
            // Handle stopping specific scrape or all scrapes
            if (data.item_id) {
              removeActiveScrape(data.item_id)
              clearProcessedForScrape(data.item_id)
              addActivityEvent({
                type: "info",
                message: data.message || `Scrape stopped: ${data.item_id}`,
                timestamp: data.timestamp,
              })
              // Check if there are remaining active scrapes
              const remainingScrapes = useScraperStore.getState().activeScrapes
              if (Object.keys(remainingScrapes).length === 0) {
                // No more active scrapes - clear state
                stopScraping()
              }
            } else {
              // Clear all deduplication tracking when all scrapes stop
              processedScrapedJobs.clear()
              processedSavedJobs.clear()
              stopScraping()
              addActivityEvent({
                type: "info",
                message: data.message || "All scrapes stopped",
                timestamp: data.timestamp,
              })
            }
            break

          case "scrape_continuing":
            // Current scrape was stopped but more scrapes are pending
            addActivityEvent({
              type: "info",
              message: data.message || `${data.remaining_scrapes} scrape(s) remaining`,
              timestamp: data.timestamp,
            })
            // Update active scrapes with remaining scrapes
            if (data.active_scrapes) {
              // Sync remaining active scrapes
              const currentState = useScraperStore.getState()
              for (const [id, info] of Object.entries(data.active_scrapes)) {
                if (!(id in currentState.activeScrapes)) {
                  useScraperStore.getState().addActiveScrape(id, info as any)
                }
              }
            }
            break

          case "request_completed":
            stopScraping()
            addActivityEvent({
              type: "success",
              message: "Request completed",
              timestamp: new Date().toISOString(),
            })
            break

          case "request_failed":
            stopScraping()
            addActivityEvent({
              type: "error",
              message: `Request failed: ${data.error}`,
              timestamp: new Date().toISOString(),
            })
            break

          // Log events
          case "log":
          case "log_entry":
          case "pipeline_log":
            addLog({
              level: data.level?.toUpperCase() || "INFO",
              message: data.message || JSON.stringify(data),
              timestamp: data.timestamp || new Date().toISOString(),
              module: data.module || data.stage || "pipeline",
            })
            break

          // Error events
          case "error":
            addActivityEvent({
              type: "error",
              message: data.message || "Unknown error",
              timestamp: new Date().toISOString(),
            })
            break

          default:
            // Log unknown message types
            console.log("Unknown WebSocket message type:", type, data)
        }
      } catch (error) {
        console.error("Error parsing WebSocket message:", error)
        logDebug("error", "parse_error", { error: String(error), raw: event.data })
      }
    },
    [
      logDebug,
      addActivityEvent,
      addLog,
      updatePipelineStage,
      updateStats,
      addDiscoveredJob,
      addFetchedJob,
      addSavedJob,
      stopScraping,
      addSearchHistory,
      syncState,
      updateElapsedTime,
      addActiveScrape,
      removeActiveScrape,
      updateActiveScrape,
    ]
  )

  // Connect to WebSocket
  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      return
    }

    if (reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
      console.error("Max reconnection attempts reached")
      addActivityEvent({
        type: "error",
        message: "Max reconnection attempts reached. Please refresh the page.",
        timestamp: new Date().toISOString(),
      })
      return
    }

    setConnecting(true)

    try {
      const ws = new WebSocket(WS_URL)

      ws.onopen = () => {
        console.log("WebSocket connected")
        setConnected(true)
        resetReconnectAttempts()
        addActivityEvent({
          type: "success",
          message: "Connected to server",
          timestamp: new Date().toISOString(),
        })

        // Start ping interval
        pingIntervalRef.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "ping" }))
            logDebug("out", "ping", {})
          }
        }, PING_INTERVAL)
      }

      ws.onmessage = handleMessage

      ws.onclose = (event) => {
        console.log("WebSocket closed:", event.code, event.reason)
        setConnected(false)

        // Clear ping interval
        if (pingIntervalRef.current) {
          clearInterval(pingIntervalRef.current)
          pingIntervalRef.current = null
        }

        // Schedule reconnection
        if (!event.wasClean) {
          incrementReconnectAttempts()
          reconnectTimeoutRef.current = setTimeout(() => {
            connect()
          }, RECONNECT_DELAY)
        }
      }

      ws.onerror = (error) => {
        console.error("WebSocket error:", error)
        logDebug("error", "connection_error", { error: "WebSocket error" })
      }

      wsRef.current = ws
    } catch (error) {
      console.error("Failed to create WebSocket:", error)
      setConnecting(false)
    }
  }, [
    reconnectAttempts,
    setConnected,
    setConnecting,
    resetReconnectAttempts,
    incrementReconnectAttempts,
    handleMessage,
    addActivityEvent,
    logDebug,
  ])

  // Disconnect from WebSocket
  const disconnect = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current)
      reconnectTimeoutRef.current = null
    }

    if (pingIntervalRef.current) {
      clearInterval(pingIntervalRef.current)
      pingIntervalRef.current = null
    }

    if (wsRef.current) {
      wsRef.current.close(1000, "User disconnected")
      wsRef.current = null
    }

    setConnected(false)
  }, [setConnected])

  // Send a message
  const sendMessage = useCallback(
    (message: OutgoingWSMessage) => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify(message))
        logDebug("out", message.type, "data" in message ? message.data : {})
      } else {
        console.error("WebSocket not connected")
        addActivityEvent({
          type: "error",
          message: "Cannot send message: Not connected",
          timestamp: new Date().toISOString(),
        })
      }
    },
    [logDebug, addActivityEvent]
  )

  // Start scraping
  const startScrape = useCallback(
    (query: string, limit: number, filters?: Record<string, unknown>, source?: JobSourceId) => {
      startScraping(query, limit, filters)
      resetPipeline()

      // Start elapsed time timer
      timerIntervalRef.current = setInterval(() => {
        updateElapsedTime()
      }, 1000)

      sendMessage({
        type: "start",
        data: { query, limit, filters, source: source || "dice" },
      })
    },
    [startScraping, resetPipeline, updateElapsedTime, sendMessage]
  )

  // Stop scraping
  const stopScrape = useCallback(() => {
    stopScraping()

    if (timerIntervalRef.current) {
      clearInterval(timerIntervalRef.current)
      timerIntervalRef.current = null
    }

    sendMessage({ type: "stop" })
  }, [stopScraping, sendMessage])

  // Connect on mount
  useEffect(() => {
    connect()

    return () => {
      disconnect()

      if (timerIntervalRef.current) {
        clearInterval(timerIntervalRef.current)
      }
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Update timer when scraping state changes
  useEffect(() => {
    if (!scraping && timerIntervalRef.current) {
      clearInterval(timerIntervalRef.current)
      timerIntervalRef.current = null
    }
  }, [scraping])

  return {
    connected,
    connecting,
    reconnectAttempts,
    connect,
    disconnect,
    sendMessage,
    startScrape,
    stopScrape,
  }
}
