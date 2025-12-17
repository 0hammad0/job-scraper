"use client"

import { useScraperStore, useJobs } from "@/stores/scraper-store"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Badge } from "@/components/ui/badge"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Briefcase, MapPin, DollarSign, Building, Loader2, CheckCircle } from "lucide-react"
import { truncate } from "@/lib/utils"
import { cn } from "@/lib/utils"
import type { JobViewMode, JobDetail, JobSourceId } from "@/lib/types"
import { SourceBadge } from "@/components/search/source-selector"

type JobWithStatus = JobDetail & { status: "fetching" | "fetched" }

export function JobsFeed() {
  const { fetchedJobs, discoveredJobs } = useJobs()
  const { jobViewMode, setJobViewMode, setSelectedJob } = useScraperStore()

  // Create display jobs with status
  const fetchedIds = new Set(fetchedJobs.map((j) => j.id))

  const displayJobs: JobWithStatus[] = []

  // Add discovered jobs that aren't fetched yet (yellow/fetching) - show first
  discoveredJobs.forEach((job) => {
    if (!fetchedIds.has(job.id)) {
      displayJobs.push({
        ...job,
        description: "",
        skills: [],
        requirements: [],
        benefits: [],
        scraped_at: new Date().toISOString(),
        status: "fetching",
      } as JobWithStatus)
    }
  })

  // Add fetched jobs (green)
  fetchedJobs.forEach((job) => {
    displayJobs.push({ ...job, status: "fetched" })
  })

  const handleJobClick = (job: JobDetail) => {
    setSelectedJob(job)
  }

  const fetchingCount = displayJobs.filter(j => j.status === "fetching").length
  const fetchedCount = displayJobs.filter(j => j.status === "fetched").length

  return (
    <Card className="h-full flex flex-col">
      <CardHeader className="flex flex-row items-center justify-between py-2 px-4 flex-none">
        <CardTitle className="flex items-center gap-2 text-sm">
          <Briefcase className="h-4 w-4" />
          Live Jobs
          <div className="flex items-center gap-1">
            {fetchingCount > 0 && (
              <Badge variant="warning" className="text-[10px] h-5 animate-pulse">
                {fetchingCount}
              </Badge>
            )}
            {fetchedCount > 0 && (
              <Badge variant="success" className="text-[10px] h-5">
                {fetchedCount}
              </Badge>
            )}
          </div>
        </CardTitle>
        <Select
          value={jobViewMode}
          onValueChange={(v) => setJobViewMode(v as JobViewMode)}
        >
          <SelectTrigger className="h-6 w-[70px] text-[10px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="cards">Cards</SelectItem>
            <SelectItem value="list">List</SelectItem>
            <SelectItem value="compact">Compact</SelectItem>
          </SelectContent>
        </Select>
      </CardHeader>
      <CardContent className="flex-1 min-h-0 p-0">
        <ScrollArea className="h-full px-2">
          {displayJobs.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-muted-foreground p-4">
              No jobs discovered yet
            </div>
          ) : jobViewMode === "cards" ? (
            <div className="space-y-2 py-2">
              {displayJobs.slice(0, 30).map((job) => (
                <JobCard
                  key={job.id}
                  job={job}
                  onClick={() => handleJobClick(job)}
                />
              ))}
            </div>
          ) : jobViewMode === "list" ? (
            <div className="space-y-1 py-2">
              {displayJobs.slice(0, 50).map((job) => (
                <JobListItem
                  key={job.id}
                  job={job}
                  onClick={() => handleJobClick(job)}
                />
              ))}
            </div>
          ) : (
            <div className="py-1">
              {displayJobs.slice(0, 100).map((job) => (
                <JobCompactItem
                  key={job.id}
                  job={job}
                  onClick={() => handleJobClick(job)}
                />
              ))}
            </div>
          )}
        </ScrollArea>
      </CardContent>
    </Card>
  )
}

function JobCard({ job, onClick }: { job: JobWithStatus; onClick: () => void }) {
  const isFetched = job.status === "fetched"

  return (
    <button
      onClick={onClick}
      className={cn(
        "w-full rounded-lg border p-2 text-left transition-all hover:bg-accent/50",
        isFetched
          ? "border-green-500/30 bg-green-500/5"
          : "border-yellow-500/30 bg-yellow-500/5"
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            {isFetched ? (
              <CheckCircle className="h-3 w-3 text-green-500 shrink-0" />
            ) : (
              <Loader2 className="h-3 w-3 text-yellow-500 animate-spin shrink-0" />
            )}
            <h4 className="truncate text-xs font-medium">{job.title}</h4>
          </div>
          <div className="mt-0.5 flex items-center gap-1 text-[10px] text-muted-foreground pl-4">
            <Building className="h-2.5 w-2.5" />
            <span className="truncate">{job.company_name}</span>
          </div>
        </div>
      </div>

      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground pl-4">
        {job.source && (
          <SourceBadge source={job.source as JobSourceId} />
        )}
        {job.location?.display && (
          <span className="flex items-center gap-0.5">
            <MapPin className="h-2.5 w-2.5" />
            {truncate(job.location.display, 15)}
          </span>
        )}
        {job.salary?.display && (
          <span className="flex items-center gap-0.5 text-emerald-400">
            <DollarSign className="h-2.5 w-2.5" />
            {truncate(job.salary.display, 15)}
          </span>
        )}
      </div>

      {isFetched && job.skills && job.skills.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1 pl-4">
          {job.skills.slice(0, 3).map((skill) => (
            <Badge key={skill} variant="outline" className="text-[9px] h-4 px-1">
              {skill}
            </Badge>
          ))}
          {job.skills.length > 3 && (
            <Badge variant="outline" className="text-[9px] h-4 px-1">
              +{job.skills.length - 3}
            </Badge>
          )}
        </div>
      )}
    </button>
  )
}

function JobListItem({ job, onClick }: { job: JobWithStatus; onClick: () => void }) {
  const isFetched = job.status === "fetched"

  return (
    <button
      onClick={onClick}
      className={cn(
        "flex w-full items-center gap-2 rounded px-2 py-1.5 text-left transition-colors hover:bg-accent/50 border-l-2",
        isFetched
          ? "border-l-green-500 bg-green-500/5"
          : "border-l-yellow-500 bg-yellow-500/5"
      )}
    >
      {isFetched ? (
        <CheckCircle className="h-3 w-3 text-green-500 shrink-0" />
      ) : (
        <Loader2 className="h-3 w-3 text-yellow-500 animate-spin shrink-0" />
      )}
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-medium">{job.title}</p>
        <p className="truncate text-[10px] text-muted-foreground">
          {job.company_name}
          {job.location?.display && ` • ${truncate(job.location.display, 15)}`}
        </p>
      </div>
      {job.source && (
        <SourceBadge source={job.source as JobSourceId} />
      )}
      {job.salary?.display && (
        <Badge variant="outline" className="text-[9px] h-4 px-1 text-emerald-400 border-emerald-500/30 shrink-0">
          {truncate(job.salary.display, 10)}
        </Badge>
      )}
    </button>
  )
}

function JobCompactItem({ job, onClick }: { job: JobWithStatus; onClick: () => void }) {
  const isFetched = job.status === "fetched"

  return (
    <button
      onClick={onClick}
      className={cn(
        "flex w-full items-center gap-1.5 px-2 py-0.5 text-left text-[10px] transition-colors hover:bg-accent/50 rounded",
        !isFetched && "text-yellow-400"
      )}
    >
      {isFetched ? (
        <CheckCircle className="h-2.5 w-2.5 text-green-500 shrink-0" />
      ) : (
        <Loader2 className="h-2.5 w-2.5 text-yellow-500 animate-spin shrink-0" />
      )}
      {job.source && (
        <span className="text-[9px] text-muted-foreground shrink-0">[{job.source}]</span>
      )}
      <span className="truncate font-medium">{truncate(job.title, 20)}</span>
      <span className="text-muted-foreground">•</span>
      <span className="truncate text-muted-foreground">{truncate(job.company_name, 15)}</span>
      {job.salary?.display && (
        <span className="text-emerald-400 shrink-0 ml-auto">{truncate(job.salary.display, 8)}</span>
      )}
    </button>
  )
}
