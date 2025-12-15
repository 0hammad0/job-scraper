"use client"

import { useActiveScrapes } from "@/stores/scraper-store"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { Badge } from "@/components/ui/badge"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Search, Loader2, CheckCircle2 } from "lucide-react"

export function ActiveScrapesList() {
  const { activeScrapes, scraping } = useActiveScrapes()

  const scrapeEntries = Object.entries(activeScrapes)

  if (scrapeEntries.length === 0) {
    return null
  }

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-sm font-medium">
          <Search className="h-4 w-4" />
          Active Scrapes
          <Badge variant="secondary" className="ml-auto">
            {scrapeEntries.length}
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="pt-0">
        <ScrollArea className="h-[180px]">
          <div className="space-y-2">
            {scrapeEntries.map(([id, scrape]) => {
              const progress = scrape.expected > 0
                ? Math.round((scrape.saved / scrape.expected) * 100)
                : 0
              const isComplete = scrape.saved >= scrape.expected && scrape.expected > 0
              const isSearching = scrape.expected === 0

              return (
                <div
                  key={id}
                  className="rounded-lg border bg-card/50 p-2.5 space-y-1.5"
                >
                  {/* Query + Status */}
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {isComplete ? (
                        <CheckCircle2 className="h-3.5 w-3.5 text-green-500 flex-shrink-0" />
                      ) : scraping ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-500 flex-shrink-0" />
                      ) : null}
                      <span className="font-medium text-sm truncate">
                        {scrape.query}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0">
                      {scrape.errors > 0 && (
                        <Badge variant="destructive" className="text-[10px] px-1 py-0">
                          {scrape.errors}
                        </Badge>
                      )}
                      <span className="text-xs font-mono tabular-nums text-muted-foreground">
                        {scrape.saved}/{scrape.expected || "?"}
                      </span>
                    </div>
                  </div>

                  {/* Progress bar */}
                  <Progress
                    value={progress}
                    className={`h-1.5 ${isComplete ? '[&>div]:bg-green-500' : ''}`}
                  />

                  {/* Progress % and ID */}
                  <div className="flex justify-between items-center">
                    <span className={`text-xs font-medium ${isComplete ? 'text-green-500' : 'text-muted-foreground'}`}>
                      {isSearching ? "Searching..." : `${progress}%`}
                    </span>
                    <span className="text-[10px] text-muted-foreground/60 font-mono" title={id}>
                      {id.slice(0, 8)}
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        </ScrollArea>
      </CardContent>
    </Card>
  )
}
