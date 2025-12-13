"use client"

import { cn } from "@/lib/utils"
import type { StageStatus } from "@/lib/types"
import { Badge } from "@/components/ui/badge"
import { Search, FileText, Save, Check, Loader2 } from "lucide-react"

interface PipelineStageProps {
  name: string
  icon: "search" | "file" | "save"
  status: StageStatus
  queueSize: number
  processed: number
  workers: number
}

const icons = {
  search: Search,
  file: FileText,
  save: Save,
}

export function PipelineStage({
  name,
  icon,
  status,
  queueSize,
  processed,
  workers,
}: PipelineStageProps) {
  const Icon = icons[icon]

  // Fix: Calculate active workers if array
  const activeWorkerCount = Array.isArray(workers)
    ? workers.filter((w: any) => w && w.status === 'processing').length
    : (typeof workers === 'number' && status === 'active' ? workers : 0)

  // Use active count for display
  const totalWorkers = Array.isArray(workers) ? workers.length : workers

  return (
    <div className="flex flex-col items-center gap-2">
      {/* Stage Icon Container */}
      <div
        className={cn(
          "relative flex h-16 w-16 items-center justify-center rounded-xl border-2 transition-all duration-300",
          status === "idle" && "border-muted bg-muted/50 text-muted-foreground",
          status === "active" && "border-primary bg-primary/10 text-primary animate-glow-pulse",
          status === "complete" && "border-green-500 bg-green-500/10 text-green-500",
          status === "error" && "border-destructive bg-destructive/10 text-destructive"
        )}
      >
        {status === "complete" ? (
          <Check className="h-6 w-6" />
        ) : status === "active" ? (
          <Loader2 className="h-6 w-6 animate-spin" />
        ) : (
          <Icon className="h-6 w-6" />
        )}

        {/* Counter Badge */}
        {processed > 0 && (
          <Badge
            variant={status === "complete" ? "success" : "default"}
            className={cn(
              "absolute -right-2 -top-2 h-6 min-w-[1.5rem] justify-center px-1.5",
              processed > 0 && "animate-pop-in"
            )}
          >
            {processed}
          </Badge>
        )}
      </div>

      {/* Stage Info */}
      <div className="text-center">
        <p className="text-sm font-medium">{name}</p>
        <p className="text-xs text-muted-foreground">
          {activeWorkerCount > 0 ? (
            <span className="text-primary font-bold">{activeWorkerCount} active</span>
          ) : (
            <span>{totalWorkers} workers</span>
          )}
        </p>
      </div>

      {/* Queue Info */}
      {status === "active" && queueSize > 0 && (
        <p className="text-xs text-muted-foreground">
          {queueSize} in queue
        </p>
      )}
    </div>
  )
}
