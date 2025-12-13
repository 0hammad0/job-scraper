"use client"

import { useStats, useScraping } from "@/stores/scraper-store"
import { StatCard } from "./stat-card"
import { Search, FileCheck, Database, AlertTriangle } from "lucide-react"

export function StatsGrid() {
  const stats = useStats()
  const { scraping } = useScraping()

  const scrapedPercentage =
    stats.jobs_found > 0
      ? Math.round((stats.jobs_scraped / stats.jobs_found) * 100)
      : 0

  const savedPercentage =
    stats.jobs_found > 0
      ? Math.round((stats.jobs_saved / stats.jobs_found) * 100)
      : 0

  const errorPercentage =
    stats.jobs_found > 0
      ? Math.round((stats.errors / stats.jobs_found) * 100)
      : 0

  // Only show Scraped/Saved stats while actively scraping
  const showScrapingStats = scraping

  return (
    <div className={`grid grid-cols-2 gap-4 ${showScrapingStats ? 'lg:grid-cols-4' : 'lg:grid-cols-2'}`}>
      <StatCard
        title="Jobs Found"
        value={stats.jobs_found}
        icon={Search}
        color="blue"
        progress={100}
      />
      {showScrapingStats && (
        <>
          <StatCard
            title="Scraped"
            value={stats.jobs_scraped}
            icon={FileCheck}
            color="green"
            progress={scrapedPercentage}
            percentage={scrapedPercentage}
          />
          <StatCard
            title="Saved"
            value={stats.jobs_saved}
            icon={Database}
            color="green"
            progress={savedPercentage}
            percentage={savedPercentage}
          />
        </>
      )}
      <StatCard
        title="Errors"
        value={stats.errors}
        icon={AlertTriangle}
        color="red"
        progress={errorPercentage}
        percentage={errorPercentage}
      />
    </div>
  )
}
