"use client"

import { useScraperStore, useScraping } from "@/stores/scraper-store"
import { Slider } from "@/components/ui/slider"
import { Label } from "@/components/ui/label"

export function LimitSlider() {
  const { currentLimit } = useScraperStore()
  const { scraping } = useScraping()

  // We need to use a local state approach since currentLimit is set during startScraping
  // For the slider, we'll manage it separately
  const handleChange = (value: number[]) => {
    // Update the store's currentLimit
    useScraperStore.setState({ currentLimit: value[0] })
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <Label className="text-sm font-medium">Job Limit</Label>
        <span className="text-sm font-semibold text-primary">{currentLimit}</span>
      </div>

      <Slider
        value={[currentLimit]}
        onValueChange={handleChange}
        min={1}
        max={100}
        step={1}
        disabled={scraping}
        className="py-2"
      />

      <div className="flex justify-between text-xs text-muted-foreground">
        <span>1</span>
        <span>25</span>
        <span>50</span>
        <span>75</span>
        <span>100</span>
      </div>

      <p className="text-xs text-muted-foreground">
        Maximum number of jobs to scrape
      </p>
    </div>
  )
}
