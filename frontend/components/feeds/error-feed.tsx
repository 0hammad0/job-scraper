"use client"

import { useFeeds } from "@/stores/scraper-store"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Badge } from "@/components/ui/badge"
import { AlertTriangle, XCircle } from "lucide-react"
import { formatTimestamp } from "@/lib/utils"

export function ErrorFeed() {
  const { activityEvents } = useFeeds()

  const errors = activityEvents.filter((event) => event.type === "error")

  return (
    <Card className="h-full flex flex-col overflow-hidden">
      <CardHeader className="flex flex-row items-center justify-between py-2 px-4 flex-none">
        <CardTitle className="flex items-center gap-2 text-sm">
          <AlertTriangle className="h-4 w-4 text-destructive" />
          Errors
          {errors.length > 0 && (
            <Badge variant="destructive" className="text-xs h-5">
              {errors.length}
            </Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="flex-1 min-h-0 p-0 overflow-hidden">
        <ScrollArea className="h-full max-h-full px-2">
          {errors.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-muted-foreground">
              No errors
            </div>
          ) : (
            <div className="p-1 space-y-0.5">
              {[...errors].reverse().map((error) => (
                <div
                  key={error.id}
                  className="flex items-center gap-1.5 rounded px-1.5 py-0.5 bg-destructive/5 border border-destructive/20"
                >
                  <XCircle className="h-3 w-3 text-destructive shrink-0" />
                  <span className="shrink-0 text-[10px] text-muted-foreground/70">
                    {formatTimestamp(error.timestamp)}
                  </span>
                  <p className="text-[10px] text-destructive truncate">{error.message}</p>
                </div>
              ))}
            </div>
          )}
        </ScrollArea>
      </CardContent>
    </Card>
  )
}
