"use client"

import { useEffect, useState } from "react"
import { useScraperStore, useUI, useJobs } from "@/stores/scraper-store"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import {
  Building,
  MapPin,
  DollarSign,
  Calendar,
  Briefcase,
  Globe,
  ExternalLink,
  Code,
  X,
  Clock,
  CheckCircle,
  Loader2,
} from "lucide-react"
import { formatRelativeTime } from "@/lib/utils"
import type { JobDetail, JobSourceId } from "@/lib/types"
import { SourceBadge } from "@/components/search/source-selector"

// Source display names for the "View on" button
const sourceDisplayNames: Record<string, string> = {
  dice: "Dice.com",
  linkedin: "LinkedIn",
  indeed: "Indeed",
  glassdoor: "Glassdoor",
  ziprecruiter: "ZipRecruiter",
}

export function JobDetailModal() {
  const { selectedJob } = useUI()
  const { fetchedJobs, savedJobs } = useJobs()
  const { setSelectedJob } = useScraperStore()
  const [currentJob, setCurrentJob] = useState<JobDetail | null>(null)

  // Update current job when fetchedJobs or savedJobs change (live updates)
  useEffect(() => {
    if (selectedJob) {
      // First check savedJobs (most complete), then fetchedJobs, then use selectedJob
      const savedVersion = savedJobs.find(j => j.id === selectedJob.id)
      const fetchedVersion = fetchedJobs.find(j => j.id === selectedJob.id)
      setCurrentJob(savedVersion || fetchedVersion || selectedJob)
    } else {
      setCurrentJob(null)
    }
  }, [selectedJob, fetchedJobs, savedJobs])

  const handleClose = () => {
    setSelectedJob(null)
  }

  if (!currentJob) return null

  const hasDescription = currentJob.description && currentJob.description.length > 50
  const hasSkills = currentJob.skills && currentJob.skills.length > 0

  return (
    <Dialog open={!!selectedJob} onOpenChange={(open) => !open && handleClose()}>
      <DialogContent className="max-w-3xl max-h-[90vh] p-0 gap-0">
        {/* Header */}
        <DialogHeader className="p-6 pb-4 border-b">
          <div className="flex items-start justify-between gap-4">
            <div className="flex-1 min-w-0">
              <DialogTitle className="text-xl font-semibold leading-tight">
                {currentJob.title}
              </DialogTitle>
              <div className="flex items-center gap-2 mt-2 text-muted-foreground">
                <Building className="h-4 w-4 shrink-0" />
                <span className="font-medium text-foreground">{currentJob.company_name}</span>
                {currentJob.location?.display && (
                  <>
                    <span>•</span>
                    <MapPin className="h-4 w-4 shrink-0" />
                    <span>{currentJob.location.display}</span>
                  </>
                )}
              </div>
            </div>
            <Button variant="ghost" size="icon" onClick={handleClose} className="shrink-0">
              <X className="h-4 w-4" />
            </Button>
          </div>

          {/* Quick Info Badges */}
          <div className="flex flex-wrap gap-2 mt-4">
            {currentJob.source && (
              <SourceBadge source={currentJob.source as JobSourceId} />
            )}
            {currentJob.salary?.display && (
              <Badge variant="outline" className="bg-emerald-500/10 text-emerald-500 border-emerald-500/30">
                <DollarSign className="h-3 w-3 mr-1" />
                {currentJob.salary.display}
              </Badge>
            )}
            {currentJob.is_remote && (
              <Badge variant="outline" className="bg-blue-500/10 text-blue-500 border-blue-500/30">
                <Globe className="h-3 w-3 mr-1" />
                Remote
              </Badge>
            )}
            {currentJob.employment_type && (
              <Badge variant="outline">
                <Briefcase className="h-3 w-3 mr-1" />
                {currentJob.employment_type}
              </Badge>
            )}
            {hasDescription ? (
              <Badge variant="outline" className="bg-green-500/10 text-green-500 border-green-500/30">
                <CheckCircle className="h-3 w-3 mr-1" />
                Full Details
              </Badge>
            ) : (
              <Badge variant="outline" className="bg-yellow-500/10 text-yellow-500 border-yellow-500/30">
                <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                Fetching Details...
              </Badge>
            )}
          </div>
        </DialogHeader>

        {/* Content */}
        <ScrollArea className="flex-1 max-h-[50vh]">
          <div className="p-6 space-y-6">
            {/* Skills */}
            {hasSkills && (
              <div>
                <h4 className="flex items-center gap-2 text-sm font-semibold mb-3">
                  <Code className="h-4 w-4" />
                  Skills & Technologies
                </h4>
                <div className="flex flex-wrap gap-2">
                  {currentJob.skills!.map((skill) => (
                    <Badge key={skill} variant="secondary" className="text-xs">
                      {skill}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {hasSkills && hasDescription && <Separator />}

            {/* Description */}
            {hasDescription ? (
              <div>
                <h4 className="text-sm font-semibold mb-3">Job Description</h4>
                <div className="prose prose-sm max-w-none text-muted-foreground">
                  <div className="whitespace-pre-wrap text-sm leading-relaxed">
                    {currentJob.description}
                  </div>
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center py-12 text-center">
                <Loader2 className="h-8 w-8 text-muted-foreground animate-spin mb-4" />
                <p className="text-muted-foreground">Fetching job details...</p>
                <p className="text-xs text-muted-foreground mt-1">
                  Full description will appear automatically when loaded
                </p>
              </div>
            )}

            {/* Meta Info */}
            <Separator />
            <div className="grid grid-cols-2 gap-4 text-sm">
              {currentJob.posted_date && (
                <div className="flex items-center gap-2 text-muted-foreground">
                  <Calendar className="h-4 w-4" />
                  <span>Posted {formatRelativeTime(currentJob.posted_date)}</span>
                </div>
              )}
              {currentJob.scraped_at && (
                <div className="flex items-center gap-2 text-muted-foreground">
                  <Clock className="h-4 w-4" />
                  <span>Scraped {formatRelativeTime(currentJob.scraped_at)}</span>
                </div>
              )}
            </div>
          </div>
        </ScrollArea>

        {/* Footer */}
        <div className="p-4 border-t bg-muted/30 flex items-center justify-between">
          <p className="text-xs text-muted-foreground">
            Job ID: {currentJob.id?.slice(0, 12)}...
          </p>
          <div className="flex gap-2">
            {currentJob.detail_url && (
              <Button variant="outline" size="sm" asChild>
                <a
                  href={currentJob.detail_url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <ExternalLink className="h-4 w-4 mr-2" />
                  View on {sourceDisplayNames[currentJob.source || "dice"] || "Source"}
                </a>
              </Button>
            )}
            <Button size="sm" onClick={handleClose}>
              Close
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
