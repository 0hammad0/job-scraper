"use client"

import { useScraperStore, useFilters } from "@/stores/scraper-store"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { X } from "lucide-react"

export function ActiveFilters() {
  const { setFilters, resetFilters } = useScraperStore()
  const { filters } = useFilters()

  const activeFilters: { key: string; label: string; onRemove: () => void }[] = []

  if (filters.location) {
    activeFilters.push({
      key: "location",
      label: `Location: ${filters.location}`,
      onRemove: () => setFilters({ location: "" }),
    })
  }

  if (filters.radius !== 25) {
    activeFilters.push({
      key: "radius",
      label: `Radius: ${filters.radius}mi`,
      onRemove: () => setFilters({ radius: 25 }),
    })
  }

  if (filters.workType !== "any") {
    activeFilters.push({
      key: "workType",
      label: `Work: ${filters.workType}`,
      onRemove: () => setFilters({ workType: "any" }),
    })
  }

  filters.employmentTypes.forEach((type) => {
    activeFilters.push({
      key: `emp-${type}`,
      label: type.charAt(0).toUpperCase() + type.slice(1),
      onRemove: () =>
        setFilters({
          employmentTypes: filters.employmentTypes.filter((t) => t !== type),
        }),
    })
  })

  if (filters.minSalary > 0) {
    activeFilters.push({
      key: "minSalary",
      label: `Min: $${(filters.minSalary / 1000).toFixed(0)}K`,
      onRemove: () => setFilters({ minSalary: 0 }),
    })
  }

  if (filters.maxSalary > 0) {
    activeFilters.push({
      key: "maxSalary",
      label: `Max: $${(filters.maxSalary / 1000).toFixed(0)}K`,
      onRemove: () => setFilters({ maxSalary: 0 }),
    })
  }

  if (filters.postedDate !== "any") {
    const labels: Record<string, string> = {
      "24h": "Last 24h",
      "3d": "Last 3 days",
      "7d": "Last week",
      "30d": "Last month",
    }
    activeFilters.push({
      key: "postedDate",
      label: labels[filters.postedDate] || filters.postedDate,
      onRemove: () => setFilters({ postedDate: "any" }),
    })
  }

  if (activeFilters.length === 0) {
    return null
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <label className="text-xs text-muted-foreground">Active Filters</label>
        <Button
          variant="ghost"
          size="sm"
          className="h-6 px-2 text-xs"
          onClick={resetFilters}
        >
          Clear all
        </Button>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {activeFilters.map((filter) => (
          <Badge
            key={filter.key}
            variant="secondary"
            className="gap-1 pr-1 text-xs"
          >
            {filter.label}
            <button
              onClick={filter.onRemove}
              className="ml-1 rounded-full hover:bg-muted-foreground/20"
            >
              <X className="h-3 w-3" />
            </button>
          </Badge>
        ))}
      </div>
    </div>
  )
}
