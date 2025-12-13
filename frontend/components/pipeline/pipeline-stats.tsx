"use client"

import { useStats, useScraping } from "@/stores/scraper-store"
import { Activity, AlertCircle, RotateCw, Clock } from "lucide-react"
import { formatDuration } from "@/lib/utils"

export function PipelineStats() {
  const stats = useStats()
  const { elapsedSeconds } = useScraping()

  const throughput =
    elapsedSeconds > 0
      ? ((stats.jobs_scraped / elapsedSeconds) * 60).toFixed(1)
      : "0.0"

  return (
    <div className="grid grid-cols-4 gap-2 rounded-lg bg-muted/50 p-3">
      <div className="flex items-center gap-2">
        <Activity className="h-4 w-4 text-primary" />
        <div>
          <p className="text-xs text-muted-foreground">Throughput</p>
          <p className="text-sm font-semibold">{throughput}/min</p>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <AlertCircle className="h-4 w-4 text-destructive" />
        <div>
          <p className="text-xs text-muted-foreground">Errors</p>
          <p className="text-sm font-semibold">{stats.errors}</p>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <RotateCw className="h-4 w-4 text-yellow-500" />
        <div>
          <p className="text-xs text-muted-foreground">Queue</p>
          <p className="text-sm font-semibold">{stats.queue_size}</p>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <Clock className="h-4 w-4 text-muted-foreground" />
        <div>
          <p className="text-xs text-muted-foreground">Elapsed</p>
          <p className="text-sm font-semibold">{formatDuration(elapsedSeconds)}</p>
        </div>
      </div>
    </div>
  )
}
