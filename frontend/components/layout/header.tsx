"use client"

import { useScraperStore, useScraping, useConnection } from "@/stores/scraper-store"
import { formatDuration } from "@/lib/utils"
import { Moon, Sun, Menu, Wifi, WifiOff } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"

export function Header() {
  const { theme, toggleTheme, sidebarOpen, setSidebarOpen } = useScraperStore()
  const { scraping, elapsedSeconds, currentQuery, currentFilters } = useScraping()
  const { connected, connecting } = useConnection()

  // Build filter summary for display
  const getFilterSummary = () => {
    const parts: string[] = []
    if (currentFilters.location) parts.push(currentFilters.location)
    if (currentFilters.workType && currentFilters.workType !== "any") parts.push(currentFilters.workType)
    if (currentFilters.employmentTypes?.length) parts.push(currentFilters.employmentTypes.join(", "))
    if (currentFilters.minSalary) parts.push(`$${(currentFilters.minSalary / 1000).toFixed(0)}K+`)
    if (currentFilters.postedDate && currentFilters.postedDate !== "any") {
      const labels: Record<string, string> = { "24h": "24h", "3d": "3 days", "7d": "7 days", "30d": "30 days" }
      parts.push(labels[currentFilters.postedDate] || currentFilters.postedDate)
    }
    return parts
  }

  const filterSummary = getFilterSummary()

  return (
    <header className="sticky top-0 z-40 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/60">
      {/* System Status Bar */}
      <div className="flex h-8 items-center justify-between border-b bg-muted/50 px-4 text-xs">
        <div className="flex items-center gap-2">
          {connected ? (
            <>
              <Wifi className="h-3 w-3 text-green-500" />
              <span className="text-green-500">Connected</span>
            </>
          ) : connecting ? (
            <>
              <Wifi className="h-3 w-3 animate-pulse text-yellow-500" />
              <span className="text-yellow-500">Connecting...</span>
            </>
          ) : (
            <>
              <WifiOff className="h-3 w-3 text-red-500" />
              <span className="text-red-500">Disconnected</span>
            </>
          )}
        </div>
        <div className="flex items-center gap-4">
          {scraping && (
            <div className="flex items-center gap-2">
              <span className="text-muted-foreground">
                Scraping: &quot;{currentQuery}&quot;
              </span>
              {filterSummary.length > 0 && (
                <div className="flex items-center gap-1">
                  {filterSummary.map((filter, i) => (
                    <Badge key={i} variant="outline" className="text-[10px] px-1.5 py-0">
                      {filter}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          )}
          <span className="font-mono text-muted-foreground">
            {formatDuration(elapsedSeconds)}
          </span>
        </div>
      </div>

      {/* Main Header */}
      <div className="flex h-14 items-center justify-between px-4">
        <div className="flex items-center gap-4">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setSidebarOpen(!sidebarOpen)}
          >
            <Menu className="h-5 w-5" />
          </Button>
          <div>
            <h1 className="text-lg font-semibold">Dice.com Job Scraper</h1>
            <p className="text-xs text-muted-foreground">
              {scraping
                ? `Scraping jobs for "${currentQuery}"...`
                : "Ready to search"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {/* Theme Toggle */}
          <Button
            variant="ghost"
            size="icon"
            onClick={toggleTheme}
            title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
          >
            {theme === "dark" ? (
              <Sun className="h-5 w-5" />
            ) : (
              <Moon className="h-5 w-5" />
            )}
          </Button>
        </div>
      </div>
    </header>
  )
}
