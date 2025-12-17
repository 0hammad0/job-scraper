"use client"

import { useEffect, useState } from "react"
import { useScraperStore, useSources } from "@/stores/scraper-store"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Loader2 } from "lucide-react"
import type { JobSourceId, JobSourceConfig } from "@/lib/types"

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

// Source icons mapping
const sourceIcons: Record<string, string> = {
  dice: "🎲",
  linkedin: "💼",
  indeed: "🔍",
  glassdoor: "🚪",
  ziprecruiter: "⚡",
}

// Source colors for badges
const sourceColors: Record<string, string> = {
  dice: "bg-red-500/20 text-red-400 border-red-500/20",
  linkedin: "bg-blue-500/20 text-blue-400 border-blue-500/20",
  indeed: "bg-indigo-500/20 text-indigo-400 border-indigo-500/20",
  glassdoor: "bg-green-500/20 text-green-400 border-green-500/20",
  ziprecruiter: "bg-emerald-500/20 text-emerald-400 border-emerald-500/20",
}

export function SourceSelector() {
  const { availableSources, selectedSource, sourcesLoading } = useSources()
  const { setAvailableSources, setSelectedSource, setSourcesLoading } = useScraperStore()
  const [hasFetched, setHasFetched] = useState(false)

  // Fetch available sources on mount (independent of WebSocket connection)
  useEffect(() => {
    if (hasFetched) return

    async function fetchSources() {
      setSourcesLoading(true)
      console.log("[SourceSelector] Fetching sources from:", `${API_URL}/sources`)
      try {
        const response = await fetch(`${API_URL}/sources`)
        console.log("[SourceSelector] Response status:", response.status, response.ok)
        if (response.ok) {
          const data = await response.json()
          console.log("[SourceSelector] Received sources:", data.sources?.length, data.sources?.map((s: JobSourceConfig) => s.id))
          if (data.sources && data.sources.length > 0) {
            setAvailableSources(data.sources)
            setHasFetched(true)
          } else {
            console.warn("[SourceSelector] No sources in response, using defaults")
            setDefaultSources()
          }
        } else {
          console.error("[SourceSelector] Response not OK:", response.status)
          setDefaultSources()
        }
      } catch (error) {
        console.error("[SourceSelector] Failed to fetch sources:", error)
        setDefaultSources()
      } finally {
        setSourcesLoading(false)
      }
    }

    function setDefaultSources() {
      // Set default sources if fetch fails - include all known sources
      setAvailableSources([
        {
          id: "dice",
          name: "dice",
          display_name: "Dice.com",
          description: "Tech-focused job board",
          icon: "Dice",
          color: "#e53935",
          requires_browser: true,
          max_results: 100,
          supported_filters: [],
        },
        {
          id: "linkedin",
          name: "linkedin",
          display_name: "LinkedIn",
          description: "Professional networking platform",
          icon: "Linkedin",
          color: "#0077B5",
          requires_browser: false,
          max_results: 100,
          supported_filters: [],
        },
        {
          id: "indeed",
          name: "indeed",
          display_name: "Indeed",
          description: "Job search engine",
          icon: "Search",
          color: "#2164f3",
          requires_browser: false,
          max_results: 100,
          supported_filters: [],
        },
        {
          id: "glassdoor",
          name: "glassdoor",
          display_name: "Glassdoor",
          description: "Jobs with company reviews",
          icon: "Building",
          color: "#0caa41",
          requires_browser: false,
          max_results: 100,
          supported_filters: [],
        },
        {
          id: "ziprecruiter",
          name: "ziprecruiter",
          display_name: "ZipRecruiter",
          description: "AI-powered job matching",
          icon: "Zap",
          color: "#5b9c45",
          requires_browser: false,
          max_results: 100,
          supported_filters: [],
        },
      ] as JobSourceConfig[])
      setHasFetched(true)  // Don't retry if using defaults
    }

    fetchSources()
  }, [hasFetched, setAvailableSources, setSourcesLoading])

  const handleSourceChange = (value: string) => {
    setSelectedSource(value as JobSourceId)
  }

  const currentSource = availableSources.find((s) => s.id === selectedSource)

  if (sourcesLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading sources...
      </div>
    )
  }

  return (
    <div className="space-y-2">
      <label className="text-sm font-medium">Job Source</label>
      <Select value={selectedSource} onValueChange={handleSourceChange}>
        <SelectTrigger className="w-full">
          <SelectValue placeholder="Select source">
            {currentSource && (
              <div className="flex items-center gap-2">
                <span>{sourceIcons[selectedSource] || "📋"}</span>
                <span>{currentSource.display_name}</span>
              </div>
            )}
          </SelectValue>
        </SelectTrigger>
        <SelectContent className="bg-popover">
          {availableSources.map((source) => (
            <SelectItem
              key={source.id}
              value={source.id}
              className="cursor-pointer py-2"
            >
              <div className="flex items-center gap-2 w-full">
                <span className="text-base">{sourceIcons[source.id] || "📋"}</span>
                <div className="flex flex-col flex-1 min-w-0">
                  <span className="font-medium text-foreground">{source.display_name}</span>
                  <span className="text-xs text-muted-foreground truncate">
                    {source.description}
                  </span>
                </div>
                {source.requires_browser && (
                  <Badge variant="secondary" className="ml-2 text-xs shrink-0">
                    Browser
                  </Badge>
                )}
              </div>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {currentSource && (
        <p className="text-xs text-muted-foreground">
          {currentSource.description}
          {currentSource.max_results && (
            <span className="ml-1">(Max: {currentSource.max_results} results)</span>
          )}
        </p>
      )}
    </div>
  )
}

// Badge component for displaying source in job cards/tables
export function SourceBadge({ source }: { source: JobSourceId }) {
  const colorClass = sourceColors[source] || "bg-gray-500/20 text-gray-400 border-gray-500/20"
  const icon = sourceIcons[source] || "📋"
  const displayName = source.charAt(0).toUpperCase() + source.slice(1)

  return (
    <Badge variant="outline" className={`${colorClass} text-xs`}>
      <span className="mr-1">{icon}</span>
      {displayName}
    </Badge>
  )
}
