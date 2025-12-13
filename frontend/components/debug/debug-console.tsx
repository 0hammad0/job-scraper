"use client"

import { useEffect, useRef, useState } from "react"
import { useScraperStore, useFeeds } from "@/stores/scraper-store"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Badge } from "@/components/ui/badge"
import { Bug, Trash2, ChevronDown, ChevronRight } from "lucide-react"
import { formatTimestamp, truncate } from "@/lib/utils"
import { cn } from "@/lib/utils"

export function DebugConsole() {
  const { debugMessages, autoScrollLogs } = useFeeds()
  const { clearDebugMessages } = useScraperStore()
  const scrollRef = useRef<HTMLDivElement>(null)
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set())

  useEffect(() => {
    if (autoScrollLogs && scrollRef.current) {
      scrollRef.current.scrollTop = 0
    }
  }, [debugMessages, autoScrollLogs])

  const toggleExpand = (id: string) => {
    const newExpanded = new Set(expandedIds)
    if (newExpanded.has(id)) {
      newExpanded.delete(id)
    } else {
      newExpanded.add(id)
    }
    setExpandedIds(newExpanded)
  }

  const getDirectionStyles = (direction: string) => {
    switch (direction) {
      case "in":
        return { icon: "←", color: "text-green-500" }
      case "out":
        return { icon: "→", color: "text-blue-500" }
      case "error":
        return { icon: "✕", color: "text-red-500" }
      default:
        return { icon: "•", color: "text-muted-foreground" }
    }
  }

  const getTypeBadgeVariant = (type: string) => {
    if (type.includes("error") || type.includes("fail")) return "destructive"
    if (type.includes("complete") || type.includes("success")) return "success"
    if (type.includes("progress") || type.includes("start")) return "default"
    if (type.includes("job")) return "secondary"
    return "outline"
  }

  return (
    <Card className="h-full flex flex-col overflow-hidden">
      <CardHeader className="flex flex-row items-center justify-between py-2 px-4 flex-none">
        <CardTitle className="flex items-center gap-2 text-sm">
          <Bug className="h-4 w-4" />
          Debug
          {debugMessages.length > 0 && (
            <Badge variant="secondary" className="text-xs h-5">
              {debugMessages.length}
            </Badge>
          )}
        </CardTitle>
        <Button
          variant="ghost"
          size="sm"
          className="h-6 w-6 p-0"
          onClick={clearDebugMessages}
          disabled={debugMessages.length === 0}
        >
          <Trash2 className="h-3 w-3" />
        </Button>
      </CardHeader>
      <CardContent className="flex-1 min-h-0 p-0 overflow-hidden">
        <ScrollArea className="h-full max-h-full rounded bg-muted/30 mx-2 mb-2" ref={scrollRef}>
          {debugMessages.length === 0 ? (
            <div className="flex h-full items-center justify-center p-4 font-mono text-xs text-muted-foreground">
              No WebSocket messages yet
            </div>
          ) : (
            <div className="p-1 font-mono text-[9px] leading-tight space-y-0.5">
              {[...debugMessages].reverse().map((msg) => {
                const dirStyles = getDirectionStyles(msg.direction)
                const isExpanded = expandedIds.has(msg.id)

                return (
                  <div key={msg.id} className="group">
                    <button
                      className="flex w-full items-center gap-1 rounded px-0.5 py-0 text-left hover:bg-accent/50"
                      onClick={() => toggleExpand(msg.id)}
                    >
                      <span className="shrink-0 text-muted-foreground/60">
                        {formatTimestamp(msg.timestamp)}
                      </span>
                      <span className={cn("shrink-0", dirStyles.color)}>
                        {dirStyles.icon}
                      </span>
                      <Badge
                        variant={getTypeBadgeVariant(msg.type) as "default"}
                        className="shrink-0 text-[7px] h-3 px-0.5"
                      >
                        {msg.type}
                      </Badge>
                      <span className="flex-1 truncate text-muted-foreground">
                        {!isExpanded && truncate(JSON.stringify(msg.data), 30)}
                      </span>
                      {isExpanded ? (
                        <ChevronDown className="h-2.5 w-2.5 shrink-0" />
                      ) : (
                        <ChevronRight className="h-2.5 w-2.5 shrink-0 opacity-0 group-hover:opacity-100" />
                      )}
                    </button>
                    {isExpanded && (
                      <div className="ml-10 mt-0.5 mb-0.5 rounded bg-background p-1">
                        <pre className="whitespace-pre-wrap break-all text-[8px]">
                          {JSON.stringify(msg.data, null, 2)}
                        </pre>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </ScrollArea>
      </CardContent>
    </Card>
  )
}
