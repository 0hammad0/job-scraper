"use client"

import { useState, useMemo } from "react"
import { useScraperStore, useJobs } from "@/stores/scraper-store"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Checkbox } from "@/components/ui/checkbox"
import { Badge } from "@/components/ui/badge"
import { TablePagination } from "./table-pagination"
import { TableActions } from "./table-actions"
import {
  Eye,
  Trash2,
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
  Database,
  Search,
  Loader2,
} from "lucide-react"
import { truncate } from "@/lib/utils"
import type { JobDetail, JobSourceId } from "@/lib/types"
import { SourceBadge } from "@/components/search/source-selector"

type SortField = "title" | "company_name" | "location" | "salary" | "scraped_at"
type SortDirection = "asc" | "desc"

export function ResultsTable() {
  const { savedJobs, fetchedJobs, selectedJobIds, loadingJobs } = useJobs()

  // Merge savedJobs and fetchedJobs, deduplicating by ID
  // savedJobs take priority (they're from DB), fetchedJobs are real-time
  const displayJobs = useMemo(() => {
    const jobMap = new Map<string, JobDetail & { displaySource: 'db' | 'realtime' }>()

    // Add saved jobs first (from DB)
    savedJobs.forEach(job => {
      jobMap.set(job.id, { ...job, displaySource: 'db' })
    })

    // Add fetched jobs (real-time) - only if not already in saved
    fetchedJobs.forEach(job => {
      if (!jobMap.has(job.id)) {
        jobMap.set(job.id, { ...job, displaySource: 'realtime' })
      }
    })

    return Array.from(jobMap.values())
  }, [savedJobs, fetchedJobs])

  const {
    toggleJobSelection,
    selectAllJobs,
    clearJobSelection,
    setSelectedJob,
    setShowDeleteConfirm,
    removeJob,
  } = useScraperStore()

  const [search, setSearch] = useState("")
  const [sortField, setSortField] = useState<SortField>("scraped_at")
  const [sortDirection, setSortDirection] = useState<SortDirection>("desc")
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)

  // Filter and sort jobs
  const filteredJobs = useMemo(() => {
    let jobs = [...displayJobs]

    // Filter by search
    if (search) {
      const searchLower = search.toLowerCase()
      jobs = jobs.filter(
        (job) =>
          job.title.toLowerCase().includes(searchLower) ||
          job.company_name.toLowerCase().includes(searchLower) ||
          job.location?.display?.toLowerCase().includes(searchLower)
      )
    }

    // Sort
    jobs.sort((a, b) => {
      let comparison = 0

      switch (sortField) {
        case "title":
          comparison = a.title.localeCompare(b.title)
          break
        case "company_name":
          comparison = a.company_name.localeCompare(b.company_name)
          break
        case "location":
          comparison = (a.location?.display || "").localeCompare(b.location?.display || "")
          break
        case "salary":
          comparison = (a.salary?.display || "").localeCompare(b.salary?.display || "")
          break
        case "scraped_at":
          // Sort by date - newest first by default
          const aDate = new Date(a.scraped_at || 0).getTime()
          const bDate = new Date(b.scraped_at || 0).getTime()
          comparison = aDate - bDate
          break
      }

      return sortDirection === "asc" ? comparison : -comparison
    })

    return jobs
  }, [displayJobs, search, sortField, sortDirection])

  // Paginate
  const paginatedJobs = useMemo(() => {
    const start = (page - 1) * pageSize
    return filteredJobs.slice(start, start + pageSize)
  }, [filteredJobs, page, pageSize])

  const totalPages = Math.ceil(filteredJobs.length / pageSize)

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortDirection(sortDirection === "asc" ? "desc" : "asc")
    } else {
      setSortField(field)
      setSortDirection("asc")
    }
  }

  const SortIcon = ({ field }: { field: SortField }) => {
    if (sortField !== field) {
      return <ArrowUpDown className="ml-2 h-4 w-4" />
    }
    return sortDirection === "asc" ? (
      <ArrowUp className="ml-2 h-4 w-4" />
    ) : (
      <ArrowDown className="ml-2 h-4 w-4" />
    )
  }

  const allSelected =
    paginatedJobs.length > 0 &&
    paginatedJobs.every((job) => selectedJobIds.has(job.id))

  const handleSelectAll = () => {
    if (allSelected) {
      clearJobSelection()
    } else {
      selectAllJobs(paginatedJobs.map((job) => job.id))
    }
  }

  const handleDeleteJob = async (jobId: string) => {
    // In a real app, this would call the API
    removeJob(jobId)
  }

  return (
    <Card className="glass-card border-white/5 bg-black/20 overflow-hidden h-full flex flex-col">
      <CardHeader className="pb-4 border-b border-white/5 flex-none">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="flex items-center gap-2 text-lg font-medium tracking-tight">
            <div className="p-2 rounded-lg bg-primary/10">
              <Database className="h-5 w-5 text-primary" />
            </div>
            Results
            <div className="flex items-center gap-1 ml-2">
              {savedJobs.length > 0 && (
                <Badge variant="secondary" className="bg-emerald-500/20 text-emerald-400 border-emerald-500/20 text-xs">
                  {savedJobs.length} DB
                </Badge>
              )}
              {fetchedJobs.filter(j => !savedJobs.some(s => s.id === j.id)).length > 0 && (
                <Badge variant="secondary" className="bg-yellow-500/20 text-yellow-400 border-yellow-500/20 text-xs animate-pulse">
                  +{fetchedJobs.filter(j => !savedJobs.some(s => s.id === j.id)).length} Live
                </Badge>
              )}
            </div>
          </CardTitle>

          <div className="flex items-center gap-2">
            <div className="relative group">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground group-focus-within:text-primary transition-colors" />
              <Input
                placeholder="Search jobs..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(1)
                }}
                className="h-8 w-48 pl-9 bg-black/20 border-white/10 focus:border-primary/50 transition-all font-mono text-xs"
              />
            </div>
            <Button
              variant="destructive"
              size="sm"
              className="h-8 text-xs"
              onClick={() => setShowDeleteConfirm(true, "all")}
              disabled={displayJobs.length === 0}
            >
              <Trash2 className="h-3 w-3 mr-1" />
              Delete All
            </Button>
            <TableActions />
          </div>
        </div>
      </CardHeader>
      <CardContent className="p-0 flex-1 flex flex-col min-h-0">
        {/* Selection toolbar */}
        {selectedJobIds.size > 0 && (
          <div className="m-4 flex-none flex items-center justify-between rounded-lg bg-primary/10 border border-primary/20 p-3 animate-fade-in">
            <span className="text-sm font-medium text-primary">
              {selectedJobIds.size} job{selectedJobIds.size !== 1 ? "s" : ""}{" "}
              selected
            </span>
            <div className="flex gap-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={clearJobSelection}
                className="hover:bg-primary/20 hover:text-primary"
              >
                Clear
              </Button>
              <Button
                variant="destructive"
                size="sm"
                onClick={() => setShowDeleteConfirm(true, "selected")}
                className="shadow-lg shadow-destructive/20"
              >
                <Trash2 className="mr-2 h-4 w-4" />
                Delete Selected
              </Button>
            </div>
          </div>
        )}

        {/* Table */}
        <div className="border-0 flex-1 overflow-auto">
          <Table>
            <TableHeader className="bg-white/5 hover:bg-white/5 sticky top-0 z-10 backdrop-blur-md">
              <TableRow className="border-white/5 hover:bg-transparent">
                <TableHead className="w-12">
                  <Checkbox
                    checked={allSelected}
                    onCheckedChange={handleSelectAll}
                    aria-label="Select all"
                    className="border-white/20 data-[state=checked]:bg-primary data-[state=checked]:border-primary"
                  />
                </TableHead>
                <TableHead>
                  <button
                    className="flex items-center font-medium hover:text-primary transition-colors"
                    onClick={() => handleSort("title")}
                  >
                    Title
                    <SortIcon field="title" />
                  </button>
                </TableHead>
                <TableHead>
                  <button
                    className="flex items-center font-medium hover:text-primary transition-colors"
                    onClick={() => handleSort("company_name")}
                  >
                    Company
                    <SortIcon field="company_name" />
                  </button>
                </TableHead>
                <TableHead className="hidden md:table-cell">
                  <button
                    className="flex items-center font-medium hover:text-primary transition-colors"
                    onClick={() => handleSort("location")}
                  >
                    Location
                    <SortIcon field="location" />
                  </button>
                </TableHead>
                <TableHead className="hidden lg:table-cell">
                  <button
                    className="flex items-center font-medium hover:text-primary transition-colors"
                    onClick={() => handleSort("salary")}
                  >
                    Salary
                    <SortIcon field="salary" />
                  </button>
                </TableHead>
                <TableHead className="hidden md:table-cell">Source</TableHead>
                <TableHead className="w-24">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loadingJobs ? (
                <TableRow className="hover:bg-transparent border-white/5">
                  <TableCell
                    colSpan={7}
                    className="h-32 text-center text-muted-foreground"
                  >
                    <div className="flex flex-col items-center gap-2">
                      <Loader2 className="w-8 h-8 animate-spin text-primary" />
                      <p>Loading jobs...</p>
                    </div>
                  </TableCell>
                </TableRow>
              ) : paginatedJobs.length === 0 ? (
                <TableRow className="hover:bg-transparent border-white/5">
                  <TableCell
                    colSpan={7}
                    className="h-32 text-center text-muted-foreground"
                  >
                    <div className="flex flex-col items-center gap-2">
                      <Search className="w-8 h-8 opacity-20" />
                      <p>{search ? "No matching jobs found" : "No jobs saved yet"}</p>
                    </div>
                  </TableCell>
                </TableRow>
              ) : (
                paginatedJobs.map((job) => {
                  const isRealtime = (job as JobDetail & { displaySource?: string }).displaySource === 'realtime'
                  return (
                  <TableRow
                    key={job.id}
                    className={`
                      border-white/5 transition-colors
                      ${selectedJobIds.has(job.id) ? "bg-primary/5" : "hover:bg-white/5"}
                      ${isRealtime ? "border-l-2 border-l-yellow-500 animate-fade-in" : ""}
                    `}
                  >
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <Checkbox
                          checked={selectedJobIds.has(job.id)}
                          onCheckedChange={() => toggleJobSelection(job.id)}
                          aria-label={`Select ${job.title}`}
                          className="border-white/20 data-[state=checked]:bg-primary data-[state=checked]:border-primary"
                        />
                        {isRealtime && (
                          <span className="w-2 h-2 rounded-full bg-yellow-500 animate-pulse" title="Live" />
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="max-w-[200px] font-medium text-foreground/90">
                      {truncate(job.title, 40)}
                    </TableCell>
                    <TableCell className="text-muted-foreground">{truncate(job.company_name, 25)}</TableCell>
                    <TableCell className="hidden md:table-cell text-muted-foreground">
                      {truncate(job.location?.display || "-", 25)}
                    </TableCell>
                    <TableCell className="hidden lg:table-cell">
                      {job.salary?.display ? (
                        <Badge variant="outline" className="border-emerald-500/30 text-emerald-400 bg-emerald-500/5 hover:bg-emerald-500/10">
                          {job.salary.display}
                        </Badge>
                      ) : (
                        <span className="text-muted-foreground">-</span>
                      )}
                    </TableCell>
                    <TableCell className="hidden md:table-cell">
                      <SourceBadge source={(job.source || "dice") as JobSourceId} />
                    </TableCell>
                    <TableCell>
                      <div className="flex gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => setSelectedJob(job)}
                          className="h-8 w-8 text-muted-foreground hover:text-primary hover:bg-primary/10"
                        >
                          <Eye className="h-4 w-4" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => handleDeleteJob(job.id)}
                          className="h-8 w-8 text-muted-foreground hover:text-destructive hover:bg-destructive/10"
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                  )
                })
              )}
            </TableBody>
          </Table>
        </div>

        {/* Pagination */}
        {filteredJobs.length > 0 && (
          <div className="p-4 border-t border-white/5 bg-white/2">
            <TablePagination
              page={page}
              pageSize={pageSize}
              totalItems={filteredJobs.length}
              totalPages={totalPages}
              onPageChange={setPage}
              onPageSizeChange={(size) => {
                setPageSize(size)
                setPage(1)
              }}
            />
          </div>
        )}
      </CardContent>
    </Card>
  )
}
