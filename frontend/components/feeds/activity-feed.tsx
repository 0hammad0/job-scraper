"use client"

import { useEffect, useRef } from "react"
import { useScraperStore, useFeeds } from "@/stores/scraper-store"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Badge } from "@/components/ui/badge"
import { Trash2, Activity, CheckCircle, XCircle, AlertTriangle, Info } from "lucide-react"
import { formatTimestamp } from "@/lib/utils"
import { cn } from "@/lib/utils"

export function ActivityFeed() {
  const { activityEvents, autoScrollLogs } = useFeeds()
  const { clearActivityEvents } = useScraperStore()
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (autoScrollLogs && scrollRef.current) {
      scrollRef.current.scrollTop = 0
    }
  }, [activityEvents, autoScrollLogs])

  const getEventIcon = (type: string) => {
    switch (type) {
      case "success":
        return <CheckCircle className="h-3 w-3 text-green-500" />
      case "error":
        return <XCircle className="h-3 w-3 text-red-500" />
      case "warning":
        return <AlertTriangle className="h-3 w-3 text-yellow-500" />
      default:
        return <Info className="h-3 w-3 text-blue-500" />
    }
  }

  return (
    <Card className="h-full flex flex-col">
      <CardHeader className="flex flex-row items-center justify-between py-2 px-4 flex-none">
        <CardTitle className="flex items-center gap-2 text-sm">
          <Activity className="h-4 w-4" />
          Activity
          {activityEvents.length > 0 && (
            <Badge variant="secondary" className="text-xs h-5">
              {activityEvents.length}
            </Badge>
          )}
        </CardTitle>
        <Button
          variant="ghost"
          size="sm"
          className="h-6 w-6 p-0"
          onClick={clearActivityEvents}
          disabled={activityEvents.length === 0}
        >
          <Trash2 className="h-3 w-3" />
        </Button>
      </CardHeader>
      <CardContent className="flex-1 min-h-0 p-0">
        <ScrollArea className="h-full px-2" ref={scrollRef}>
          {activityEvents.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-muted-foreground p-4">
              No activity yet
            </div>
          ) : (
            <div className="space-y-0.5 py-1">
              {[...activityEvents].reverse().map((event) => (
                <div
                  key={event.id}
                  className="flex items-center gap-2 px-2 py-1 rounded text-xs hover:bg-white/5"
                >
                  {getEventIcon(event.type)}
                  <span className="flex-1 truncate text-muted-foreground">
                    {event.message}
                  </span>
                  <span className="text-[10px] text-muted-foreground/60 shrink-0">
                    {formatTimestamp(event.timestamp)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </ScrollArea>
      </CardContent>
    </Card>
  )
}
