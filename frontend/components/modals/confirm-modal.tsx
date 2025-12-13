"use client"

import { useState } from "react"
import { useScraperStore, useUI, useJobs } from "@/stores/scraper-store"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { AlertTriangle, Loader2 } from "lucide-react"

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

export function ConfirmModal() {
  const { showDeleteConfirm, deleteTarget } = useUI()
  const { savedJobs, selectedJobIds } = useJobs()
  const { setShowDeleteConfirm, removeSelectedJobs, clearJobs } = useScraperStore()
  const [loading, setLoading] = useState(false)

  const handleClose = () => {
    setShowDeleteConfirm(false)
  }

  const handleConfirm = async () => {
    setLoading(true)
    try {
      if (deleteTarget === "selected") {
        // Delete selected jobs from backend
        const jobIds = Array.from(selectedJobIds)
        await fetch(`${API_URL}/jobs`, {
          method: "DELETE",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ job_ids: jobIds }),
        })
        removeSelectedJobs()
      } else if (deleteTarget === "all") {
        // Delete all jobs from backend
        await fetch(`${API_URL}/jobs`, {
          method: "DELETE",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ delete_all: true }),
        })
        clearJobs()
      }
    } catch (error) {
      console.error("Failed to delete jobs:", error)
    } finally {
      setLoading(false)
      handleClose()
    }
  }

  const count =
    deleteTarget === "selected" ? selectedJobIds.size : savedJobs.length
  const title =
    deleteTarget === "selected" ? "Delete Selected Jobs" : "Delete All Jobs"
  const description =
    deleteTarget === "selected"
      ? `Are you sure you want to delete ${count} selected job${count !== 1 ? "s" : ""}?`
      : `Are you sure you want to delete all ${count} job${count !== 1 ? "s" : ""}?`

  return (
    <Dialog open={showDeleteConfirm} onOpenChange={(open) => !open && handleClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <AlertTriangle className="h-5 w-5 text-destructive" />
            {title}
          </DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <DialogFooter className="mt-4">
          <Button variant="outline" onClick={handleClose} disabled={loading}>
            Cancel
          </Button>
          <Button variant="destructive" onClick={handleConfirm} disabled={loading}>
            {loading ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Deleting...
              </>
            ) : (
              "Delete"
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
