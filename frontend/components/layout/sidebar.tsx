"use client"

import { useScraperStore, useConnection, useScraping } from "@/stores/scraper-store"
import { cn } from "@/lib/utils"
import { X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { SearchForm } from "@/components/search/search-form"
import { FilterTabs } from "@/components/search/filter-tabs"
import { ActiveFilters } from "@/components/search/active-filters"
import { LimitSlider } from "@/components/search/limit-slider"

export function Sidebar() {
  const { sidebarOpen, setSidebarOpen } = useScraperStore()
  const { connected, connecting } = useConnection()
  const { scraping } = useScraping()

  return (
    <>
      {/* Overlay for mobile */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={cn(
          "fixed left-0 top-0 z-50 flex h-full w-72 flex-col border-r bg-background transition-transform duration-300 lg:relative lg:z-0 lg:translate-x-0",
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        {/* Sidebar Header */}
        <div className="flex h-14 items-center justify-between border-b px-4">
          <div className="flex items-center gap-2">
            <div
              className={cn(
                "connection-dot",
                connected
                  ? "connected"
                  : connecting
                  ? "connecting"
                  : "disconnected"
              )}
            />
            <span className="text-sm font-medium">
              {connected
                ? "Connected"
                : connecting
                ? "Connecting..."
                : "Disconnected"}
            </span>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setSidebarOpen(false)}
          >
            <X className="h-4 w-4" />
          </Button>
        </div>

        {/* Sidebar Content */}
        <ScrollArea className="flex-1">
          <div className="space-y-6 p-4">
            {/* Search Form */}
            <SearchForm />

            {/* Filters */}
            <FilterTabs />

            {/* Active Filters */}
            <ActiveFilters />

            {/* Limit Slider */}
            <LimitSlider />
          </div>
        </ScrollArea>

        {/* Sidebar Footer */}
        <div className="border-t p-4">
          <div className="text-xs text-muted-foreground">
            {scraping ? (
              <span className="flex items-center gap-2">
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-primary opacity-75" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-primary" />
                </span>
                Scraping in progress...
              </span>
            ) : (
              <span>Ready to search</span>
            )}
          </div>
        </div>
      </aside>
    </>
  )
}
