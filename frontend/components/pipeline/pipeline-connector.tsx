"use client"

import { cn } from "@/lib/utils"

interface PipelineConnectorProps {
  active: boolean
  complete: boolean
}

export function PipelineConnector({ active, complete }: PipelineConnectorProps) {
  return (
    <div className="relative flex h-16 flex-1 items-center">
      {/* Track */}
      <div
        className={cn(
          "h-1 w-full rounded-full transition-colors duration-300",
          complete ? "bg-green-500" : active ? "bg-primary/30" : "bg-muted"
        )}
      />

      {/* Flow Animation */}
      {active && !complete && (
        <div className="absolute inset-0 flex items-center overflow-hidden">
          <div className="h-1 w-full animate-flow rounded-full opacity-80" />
        </div>
      )}

      {/* Packet Dots */}
      {active && !complete && (
        <div className="absolute inset-0 flex items-center overflow-hidden">
          <div
            className="absolute h-2 w-2 rounded-full bg-primary animate-packet"
            style={{ animationDelay: "0s" }}
          />
          <div
            className="absolute h-2 w-2 rounded-full bg-primary animate-packet"
            style={{ animationDelay: "0.5s" }}
          />
          <div
            className="absolute h-2 w-2 rounded-full bg-primary animate-packet"
            style={{ animationDelay: "1s" }}
          />
        </div>
      )}

      {/* Complete Glow */}
      {complete && (
        <div className="absolute inset-0 flex items-center">
          <div className="h-1 w-full rounded-full bg-green-500 shadow-[0_0_10px_rgba(34,197,94,0.5)]" />
        </div>
      )}
    </div>
  )
}
