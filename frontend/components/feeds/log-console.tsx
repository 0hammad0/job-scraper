"use client"

import { useEffect, useRef } from "react"
import { useScraperStore, useFeeds } from "@/stores/scraper-store"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Badge } from "@/components/ui/badge"
import { Switch } from "@/components/ui/switch"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Terminal, Trash2 } from "lucide-react"
import { formatTimestamp } from "@/lib/utils"
import { cn } from "@/lib/utils"
import { useState } from "react"

type LogLevel = "ALL" | "DEBUG" | "INFO" | "WARNING" | "ERROR"

export function LogConsole() {
  const { logs, autoScrollLogs } = useFeeds()
  const { clearLogs, setAutoScrollLogs } = useScraperStore()
  const [filter, setFilter] = useState<LogLevel>("ALL")
  const scrollRef = useRef<HTMLDivElement>(null)

  const filteredLogs =
    filter === "ALL"
      ? logs
      : logs.filter((log) => log.level === filter)

  useEffect(() => {
    if (autoScrollLogs && scrollRef.current) {
      scrollRef.current.scrollTop = 0
    }
  }, [logs, autoScrollLogs])

  const getLogClass = (level: string) => {
    switch (level) {
      case "DEBUG":
        return "log-debug"
      case "INFO":
        return "log-info"
      case "WARNING":
        return "log-warning"
      case "ERROR":
        return "log-error"
      default:
        return ""
    }
  }

  return (
    <Card className="h-full flex flex-col overflow-hidden">
      <CardHeader className="flex flex-row items-center justify-between py-2 px-4 flex-none">
        <CardTitle className="flex items-center gap-2 text-sm">
          <Terminal className="h-4 w-4" />
          Logs
          {logs.length > 0 && (
            <Badge variant="secondary" className="text-xs h-5">
              {filteredLogs.length}
            </Badge>
          )}
        </CardTitle>
        <div className="flex items-center gap-1">
          <Select
            value={filter}
            onValueChange={(v) => setFilter(v as LogLevel)}
          >
            <SelectTrigger className="h-6 w-16 text-[10px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All</SelectItem>
              <SelectItem value="DEBUG">Debug</SelectItem>
              <SelectItem value="INFO">Info</SelectItem>
              <SelectItem value="WARNING">Warn</SelectItem>
              <SelectItem value="ERROR">Error</SelectItem>
            </SelectContent>
          </Select>
          <Switch
            id="auto-scroll"
            checked={autoScrollLogs}
            onCheckedChange={setAutoScrollLogs}
            className="scale-75"
          />
          <Label htmlFor="auto-scroll" className="text-[10px]">
            Auto
          </Label>
          <Button
            variant="ghost"
            size="sm"
            className="h-6 w-6 p-0"
            onClick={clearLogs}
            disabled={logs.length === 0}
          >
            <Trash2 className="h-3 w-3" />
          </Button>
        </div>
      </CardHeader>
      <CardContent className="flex-1 min-h-0 p-0 overflow-hidden">
        <ScrollArea className="h-full max-h-full rounded bg-muted/30 mx-2 mb-2" ref={scrollRef}>
          {filteredLogs.length === 0 ? (
            <div className="flex h-full items-center justify-center font-mono text-xs text-muted-foreground">
              No logs yet
            </div>
          ) : (
            <div className="font-mono text-[10px] leading-tight p-1 space-y-0.5">
              {[...filteredLogs].reverse().map((log) => (
                <div
                  key={log.id}
                  className={cn("flex gap-1 py-0.5 truncate", getLogClass(log.level))}
                >
                  <span className="shrink-0 text-muted-foreground/70">
                    {formatTimestamp(log.timestamp)}
                  </span>
                  <span className="shrink-0 w-10">
                    [{log.level.substring(0, 4)}]
                  </span>
                  {log.module && (
                    <span className="shrink-0 text-muted-foreground/70">
                      {log.module}:
                    </span>
                  )}
                  <span className="truncate">{log.message}</span>
                </div>
              ))}
            </div>
          )}
        </ScrollArea>
      </CardContent>
    </Card>
  )
}
