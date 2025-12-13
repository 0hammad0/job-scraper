"use client"

import { useEffect, useRef, useCallback } from "react"
import { useScraperStore } from "@/stores/scraper-store"
import type {
  OutgoingWSMessage,
  JobSummary,
  JobDetail,
  StageStatus,
} from "@/lib/types"

const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws"
const MAX_RECONNECT_ATTEMPTS = 10
const RECONNECT_DELAY = 3000
const PING_INTERVAL = 30000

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
            addActivityEvent({
              type: "info",
              message: `Search queued: "${data?.query || "unknown"}" (limit: ${data?.limit ?? "default"})`,
              timestamp: new Date().toISOString(),
            })
            break

          case "search_progress":
            updatePipelineStage("search", { status: "active" as StageStatus })
            // Only add activity event for "complete" phase, not every progress update
            if (data.phase === "complete") {
              addActivityEvent({
                type: "success",
                message: data.message || "Search complete",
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
              }
              addDiscoveredJob(job)
              updatePipelineStage("search", {
                queueSize: useScraperStore.getState().stats.jobs_found + 1,
              })
            }
            break

          case "search_error":
          case "search_item_failed":
            updateStats({ errors: useScraperStore.getState().stats.errors + 1 })
            addActivityEvent({
              type: "error",
              message: `Search failed: ${data.error}`,
              timestamp: data.timestamp,
            })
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

              // Also update pipeline stats
              updatePipelineStage("details", {
                processed: (useScraperStore.getState().pipelineStages.details?.processed || 0) + 1,
              })
              // Trigger save stage activity
              updatePipelineStage("save", { status: "active" as StageStatus })
            }
            break

          case "details_item_failed":
            updateStats({ errors: useScraperStore.getState().stats.errors + 1 })
            addActivityEvent({
              type: "error",
              message: `Failed to fetch details: ${data.error}`,
              timestamp: data.timestamp,
            })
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
              updatePipelineStage("save", {
                processed: useScraperStore.getState().stats.jobs_saved + 1,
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

          case "save_item_failed":
          case "save_error":
            updateStats({ errors: useScraperStore.getState().stats.errors + 1 })
            addActivityEvent({
              type: "error",
              message: `Save failed: ${data.error}`,
              timestamp: data.timestamp,
            })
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
            stopScraping()
            {
              // Handle both old format (data.result) and new format (data directly)
              const jobsFound = data.result?.total_found || data.jobs_found || 0
              const jobsSaved = data.result?.jobs_saved || data.jobs_saved || 0
              const jobsScraped = data.result?.jobs_scraped || jobsSaved
              const errors = data.result?.errors || data.errors || 0

              updateStats({
                jobs_found: jobsFound,
                jobs_scraped: jobsScraped,
                jobs_saved: jobsSaved,
                errors: errors,
              })
              addSearchHistory(
                data.query || useScraperStore.getState().currentQuery,
                jobsFound
              )
              if (data.jobs && Array.isArray(data.jobs)) {
                data.jobs.forEach((job: JobDetail) => addSavedJob(job))
              }
              addActivityEvent({
                type: "success",
                message: `Scraping complete! Saved ${jobsSaved} of ${jobsFound} jobs`,
                timestamp: data.completed_at || data.timestamp,
              })
            }
            // Mark all stages as complete
            updatePipelineStage("search", { status: "complete" as StageStatus })
            updatePipelineStage("details", { status: "complete" as StageStatus })
            updatePipelineStage("save", { status: "complete" as StageStatus })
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
            stopScraping()
            addActivityEvent({
              type: "info",
              message: "Scraping stopped",
              timestamp: data.timestamp,
            })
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
    (query: string, limit: number, filters?: Record<string, unknown>) => {
      startScraping(query, limit, filters)
      resetPipeline()

      // Start elapsed time timer
      timerIntervalRef.current = setInterval(() => {
        updateElapsedTime()
      }, 1000)

      sendMessage({
        type: "start",
        data: { query, limit, filters },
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
