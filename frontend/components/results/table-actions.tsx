"use client"

import { useScraperStore, useJobs } from "@/stores/scraper-store"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Download, Trash2, MoreHorizontal, FileJson, FileSpreadsheet } from "lucide-react"
import { downloadJson, downloadCsv } from "@/lib/utils"

export function TableActions() {
  const { savedJobs, selectedJobIds } = useJobs()
  const { setShowDeleteConfirm } = useScraperStore()

  const handleExportJson = () => {
    const jobs =
      selectedJobIds.size > 0
        ? savedJobs.filter((j) => selectedJobIds.has(j.id))
        : savedJobs

    downloadJson(jobs, `dice-jobs-${new Date().toISOString().split("T")[0]}.json`)
  }

  const handleExportCsv = () => {
    const jobs =
      selectedJobIds.size > 0
        ? savedJobs.filter((j) => selectedJobIds.has(j.id))
        : savedJobs

    const csvData = jobs.map((job) => ({
      id: job.id,
      title: job.title,
      company: job.company_name,
      location: job.location?.display || "",
      salary: job.salary?.display || "",
      employment_type: job.employment_type || "",
      is_remote: job.is_remote ? "Yes" : "No",
      skills: job.skills?.join(", ") || "",
      url: job.detail_url,
      scraped_at: job.scraped_at,
    }))

    downloadCsv(csvData, `dice-jobs-${new Date().toISOString().split("T")[0]}.csv`)
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" disabled={savedJobs.length === 0}>
          <MoreHorizontal className="h-4 w-4" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onClick={handleExportJson}>
          <FileJson className="mr-2 h-4 w-4" />
          Export JSON
          {selectedJobIds.size > 0 && ` (${selectedJobIds.size})`}
        </DropdownMenuItem>
        <DropdownMenuItem onClick={handleExportCsv}>
          <FileSpreadsheet className="mr-2 h-4 w-4" />
          Export CSV
          {selectedJobIds.size > 0 && ` (${selectedJobIds.size})`}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          onClick={() => setShowDeleteConfirm(true, "all")}
          className="text-destructive"
        >
          <Trash2 className="mr-2 h-4 w-4" />
          Delete All Jobs
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
