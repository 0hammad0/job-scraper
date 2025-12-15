"use client"

import { useEffect } from "react"
import { useWebSocket } from "@/hooks/use-websocket"
import { useScraperStore } from "@/stores/scraper-store"
import type { PipelineSyncState } from "@/stores/scraper-store"
import { Header } from "@/components/layout/header"
import { Sidebar } from "@/components/layout/sidebar"
import { MainContent } from "@/components/layout/main-content"
import { StatsGrid } from "@/components/stats/stats-grid"
import { ActiveScrapesList } from "@/components/stats/active-scrapes-list"
import { PipelineView } from "@/components/pipeline/pipeline-view"
import { ActivityFeed } from "@/components/feeds/activity-feed"
import { JobsFeed } from "@/components/feeds/jobs-feed"
import { ErrorFeed } from "@/components/feeds/error-feed"
import { LogConsole } from "@/components/feeds/log-console"
import { ResultsTable } from "@/components/results/results-table"
import { DebugConsole } from "@/components/debug/debug-console"
import { JobDetailModal } from "@/components/modals/job-detail-modal"
import { ConfirmModal } from "@/components/modals/confirm-modal"

export default function DashboardPage() {
  // Initialize WebSocket connection
  const { connected, connecting } = useWebSocket()
  const setSavedJobs = useScraperStore((state) => state.setSavedJobs)
  const setLoadingJobs = useScraperStore((state) => state.setLoadingJobs)
  const syncState = useScraperStore((state) => state.syncState)

  // Fetch existing jobs and pipeline state on mount
  useEffect(() => {
    const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

    // Fetch saved jobs from DB
    const fetchJobs = async () => {
      setLoadingJobs(true)
      try {
        const response = await fetch(`${apiUrl}/jobs?limit=500`)

        if (response.ok) {
          const data = await response.json()

          if (data.jobs && Array.isArray(data.jobs)) {
            // Transform jobs to match frontend schema
            const transformedJobs = data.jobs.map((job: Record<string, unknown>) => ({
              id: job.id || job._id || `job-${Date.now()}-${Math.random()}`,
              title: job.title || "Unknown",
              company_name: job.company_name || job.company || "Unknown",
              location: typeof job.location === 'string'
                ? { display: job.location, country: "US" }
                : (job.location as { display?: string }) || { display: "", country: "US" },
              salary: typeof job.salary === 'string'
                ? { display: job.salary, currency: "USD" }
                : (job.salary as { display?: string }) || null,
              detail_url: job.detail_url || "",
              description: job.description || "",
              skills: Array.isArray(job.skills) ? job.skills : [],
              requirements: Array.isArray(job.requirements) ? job.requirements : [],
              benefits: Array.isArray(job.benefits) ? job.benefits : [],
              workplace_types: Array.isArray(job.workplace_types) ? job.workplace_types : [],
              is_remote: Boolean(job.is_remote),
              easy_apply: Boolean(job.easy_apply),
              is_featured: Boolean(job.is_featured),
              scraped_at: job.scraped_at || new Date().toISOString(),
            }))
            setSavedJobs(transformedJobs)
          }
        }
      } catch (error) {
        console.error("Failed to fetch jobs:", error)
      } finally {
        setLoadingJobs(false)
      }
    }

    // Fetch pipeline state (for reconnecting to active scrapes)
    const fetchPipelineState = async () => {
      try {
        const response = await fetch(`${apiUrl}/pipeline/state`)
        if (response.ok) {
          const state: PipelineSyncState = await response.json()
          syncState(state)
        }
      } catch (error) {
        // API not available yet, will sync via WebSocket
        console.debug("Pipeline state fetch skipped:", error)
      }
    }

    // Run both fetches in parallel
    Promise.all([fetchJobs(), fetchPipelineState()])
  }, [setSavedJobs, setLoadingJobs, syncState])

  return (
    <div className="flex h-screen flex-col bg-background">
      {/* Header */}
      <Header />

      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar */}
        <Sidebar />

        {/* Main Content */}
        <MainContent>
          <div className="flex flex-col gap-4 h-full p-1">
            {/* Top Section: Stats & Pipeline - Fixed height */}
            <div className="flex-none space-y-4">
              <StatsGrid />
              <PipelineView />
            </div>

            {/* Middle Section: Results & Feeds - Flexible */}
            <div className="flex-1 grid grid-cols-12 gap-4 min-h-0">
              {/* Left Column: Results Table (8 cols) */}
              <div className="col-span-12 lg:col-span-8 min-h-0">
                <div className="h-full max-h-[500px]">
                  <ResultsTable />
                </div>
              </div>

              {/* Right Column: Active Scrapes, Activity & Jobs Feeds (4 cols) */}
              <div className="col-span-12 lg:col-span-4 flex flex-col gap-3 min-h-0">
                {/* Active Scrapes - Only shows when scraping */}
                <ActiveScrapesList />
                {/* Activity Feed - Fixed height */}
                <div className="h-[200px] flex-none">
                  <ActivityFeed />
                </div>
                {/* Jobs Feed - Fixed height */}
                <div className="h-[280px] flex-none">
                  <JobsFeed />
                </div>
              </div>
            </div>

            {/* Bottom Row: Logs, Errors, Debug - Fixed height */}
            <div className="flex-none grid grid-cols-12 gap-4 h-[350px]">
              <div className="col-span-12 lg:col-span-4 max-h-[350px]">
                <LogConsole />
              </div>
              <div className="col-span-12 lg:col-span-4 max-h-[350px]">
                <ErrorFeed />
              </div>
              <div className="col-span-12 lg:col-span-4 max-h-[350px]">
                <DebugConsole />
              </div>
            </div>
          </div>
        </MainContent>
      </div>

      {/* Modals */}
      <JobDetailModal />
      <ConfirmModal />
    </div>
  )
}
