"use client"

import { useStats, useScraping } from "@/stores/scraper-store"
import { PipelineStats } from "./pipeline-stats"
import { PipelineFlow } from "./pipeline-flow"
import { Progress } from "@/components/ui/progress"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"

export function PipelineView() {
  const stats = useStats()
  const { scraping } = useScraping()

  const totalProgress =
    stats.jobs_found > 0
      ? Math.round((stats.jobs_saved / stats.jobs_found) * 100)
      : 0

  return (
    <div className="space-y-6">
      {/* Main Flow Visualization */}
      <Card className="glass-card border-white/5 bg-black/20 overflow-hidden">
        <CardHeader className="pb-2 border-b border-white/5">
          <CardTitle className="text-lg font-medium tracking-tight flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-primary animate-pulse" />
            Live Pipeline
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <PipelineFlow />
        </CardContent>
      </Card>

      {/* Stats & Progress */}
      <Card className="glass-card border-white/5 bg-black/20">
        <CardContent className="p-6 space-y-6">
          <PipelineStats />

          {/* Overall Progress Bar */}
          {/* <div className="space-y-3">
            <div className="flex items-center justify-between text-xs uppercase tracking-wider font-semibold text-muted-foreground">
              <span>Overall Progress</span>
              <span className="text-primary">{totalProgress}%</span>
            </div>
            <Progress
              value={totalProgress}
              className="h-1.5 bg-white/5"
              indicatorClassName={
                totalProgress === 100
                  ? "bg-emerald-500 shadow-[0_0_10px_rgba(16,185,129,0.5)]"
                  : scraping
                    ? "bg-primary animate-pulse shadow-[0_0_10px_rgba(124,58,237,0.5)]"
                    : "bg-primary"
              }
            />
          </div> */}
        </CardContent>
      </Card>
    </div>
  )
}
