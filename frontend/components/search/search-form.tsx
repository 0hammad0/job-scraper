"use client"

import { useState, useCallback } from "react"
import { useScraperStore, useConnection, useScraping, useFilters, useSources } from "@/stores/scraper-store"
import { useWebSocket } from "@/hooks/use-websocket"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Search, Play, Square, History, X } from "lucide-react"
import { SourceSelector } from "./source-selector"

const quickSearchTags = [
  "Python Developer",
  "React Engineer",
  "DevOps",
  "Data Scientist",
  "Full Stack",
  "Java Developer",
  "Cloud Engineer",
  "Machine Learning",
]

export function SearchForm() {
  const [query, setQuery] = useState("")
  const [showHistory, setShowHistory] = useState(false)
  const { connected } = useConnection()
  const { scraping, currentQuery } = useScraping()
  const { filters, searchHistory } = useFilters()
  const { selectedSource } = useSources()
  const { currentLimit } = useScraperStore()
  const { startScrape, stopScrape } = useWebSocket()

  // Show current query from store when scraping, otherwise show local input
  const displayQuery = scraping ? currentQuery : query

  const handleSearch = useCallback(() => {
    if (!query.trim() || !connected || scraping) return

    // Convert filters to API format
    const apiFilters: Record<string, unknown> = {}
    if (filters.location) apiFilters.location = filters.location
    if (filters.radius !== 25) apiFilters.radius = filters.radius
    if (filters.workType !== "any") apiFilters.workType = filters.workType
    if (filters.employmentTypes.length > 0) apiFilters.employmentTypes = filters.employmentTypes
    if (filters.minSalary > 0) apiFilters.minSalary = filters.minSalary
    if (filters.maxSalary > 0) apiFilters.maxSalary = filters.maxSalary
    if (filters.postedDate !== "any") apiFilters.postedDate = filters.postedDate

    startScrape(query.trim(), currentLimit, apiFilters, selectedSource)
  }, [query, connected, scraping, filters, currentLimit, startScrape, selectedSource])

  const handleStop = useCallback(() => {
    stopScrape()
  }, [stopScrape])

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !scraping) {
      handleSearch()
    }
  }

  const selectFromHistory = (historyQuery: string) => {
    setQuery(historyQuery)
    setShowHistory(false)
  }

  const selectQuickTag = (tag: string) => {
    setQuery(tag)
  }

  return (
    <div className="space-y-4">
      {/* Source Selector */}
      <SourceSelector />

      <div className="space-y-2">
        <label className="text-sm font-medium">Search Jobs</label>
        <div className="relative">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="text"
            placeholder="e.g., Python Developer"
            value={displayQuery}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            onFocus={() => setShowHistory(true)}
            onBlur={() => setTimeout(() => setShowHistory(false), 200)}
            className="pl-10 pr-10"
            disabled={scraping}
          />
          {displayQuery && !scraping && (
            <button
              onClick={() => setQuery("")}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              <X className="h-4 w-4" />
            </button>
          )}

          {/* Search History Dropdown */}
          {showHistory && searchHistory.length > 0 && (
            <div className="absolute left-0 right-0 top-full z-50 mt-1 rounded-md border bg-popover p-2 shadow-md">
              <div className="mb-2 flex items-center gap-2 text-xs text-muted-foreground">
                <History className="h-3 w-3" />
                <span>Recent Searches</span>
              </div>
              {searchHistory.slice(0, 5).map((item, index) => (
                <button
                  key={index}
                  onClick={() => selectFromHistory(item.query)}
                  className="flex w-full items-center justify-between rounded px-2 py-1.5 text-sm hover:bg-accent"
                >
                  <span>{item.query}</span>
                  {item.resultCount !== undefined && (
                    <span className="text-xs text-muted-foreground">
                      {item.resultCount} jobs
                    </span>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Quick Search Tags */}
      <div className="space-y-2">
        <label className="text-xs text-muted-foreground">Quick Search</label>
        <div className="flex flex-wrap gap-1.5">
          {quickSearchTags.map((tag) => (
            <Badge
              key={tag}
              variant="outline"
              className="cursor-pointer hover:bg-accent"
              onClick={() => selectQuickTag(tag)}
            >
              {tag}
            </Badge>
          ))}
        </div>
      </div>

      {/* Action Buttons */}
      <div className="flex gap-2">
        <Button
          onClick={handleSearch}
          disabled={!query.trim() || !connected || scraping}
          className="flex-1"
        >
          <Play className="mr-2 h-4 w-4" />
          Start
        </Button>
        <Button
          variant="destructive"
          onClick={handleStop}
          disabled={!scraping}
        >
          <Square className="mr-2 h-4 w-4" />
          Stop
        </Button>
      </div>

      {/* Hints */}
      <p className="text-xs text-muted-foreground">
        {!connected
          ? "Connect to server to start scraping"
          : scraping
          ? "Scraping in progress..."
          : "Enter a job title and click Start"}
      </p>
    </div>
  )
}
