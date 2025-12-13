"use client"

import React from "react"
import { usePipeline, useStats, useScraping, useJobs } from "@/stores/scraper-store"
import { Globe, Cpu, Database, Loader2 } from "lucide-react"
import { cn } from "@/lib/utils"

export function PipelineFlow() {
    const { stages } = usePipeline()
    const stats = useStats()
    const { scraping } = useScraping()
    const { discoveredJobs, fetchedJobs } = useJobs()

    const searchStage = stages.search
    const detailsStage = stages.details
    const saveStage = stages.save

    // Calculate pending jobs in details queue
    const fetchedIds = new Set(fetchedJobs.map(j => j.id))
    const pendingDetails = discoveredJobs.filter(j => !fetchedIds.has(j.id)).length

    // Generate descriptive status for each stage
    const getSearchStatus = () => {
        if (searchStage.status === 'active') {
            if (stats.jobs_found === 0) return "Initializing browser..."
            return `Found ${stats.jobs_found} jobs`
        }
        if (searchStage.status === 'complete') return "Search complete"
        return "Waiting for query"
    }

    const getDetailsStatus = () => {
        if (detailsStage.status === 'active') {
            if (pendingDetails > 0) {
                return `Fetching details (${pendingDetails} queued)`
            }
            return "Extracting job details..."
        }
        if (detailsStage.status === 'complete') return "All details fetched"
        if (stats.jobs_scraped > 0) return `${stats.jobs_scraped} jobs processed`
        return "Waiting for jobs"
    }

    const getSaveStatus = () => {
        if (saveStage.status === 'active') {
            return "Saving to MongoDB..."
        }
        if (saveStage.status === 'complete') return "All jobs saved"
        if (stats.jobs_saved > 0) return `${stats.jobs_saved} saved to DB`
        return "Waiting for data"
    }

    return (
        <div className="relative w-full p-4">
            {/* Background Grid/Mesh */}
            <div className="absolute inset-0 bg-[linear-gradient(rgba(255,255,255,0.02)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,0.02)_1px,transparent_1px)] bg-[size:20px_20px] [mask-image:radial-gradient(ellipse_at_center,black,transparent_80%)] pointer-events-none" />

            <div className="flex items-center justify-between relative z-10 px-8 py-4">
                {/* SEARCH NODE */}
                <FlowNode
                    title="Search"
                    subtext={getSearchStatus()}
                    count={stats.jobs_found}
                    active={searchStage.status === 'active'}
                    complete={searchStage.status === 'complete'}
                    icon={<Globe className="w-6 h-6" />}
                    color="text-blue-400"
                    borderColor="border-blue-500/50"
                />

                {/* CONNECTOR 1 */}
                <FlowConnector
                    active={searchStage.status === 'active' || detailsStage.status === 'active'}
                    itemsInTransit={pendingDetails}
                />

                {/* DETAILS NODE */}
                <FlowNode
                    title="Details"
                    subtext={getDetailsStatus()}
                    count={stats.jobs_scraped}
                    active={detailsStage.status === 'active'}
                    complete={detailsStage.status === 'complete'}
                    icon={<Cpu className="w-6 h-6" />}
                    color="text-violet-400"
                    borderColor="border-violet-500/50"
                    queueCount={pendingDetails}
                />

                {/* CONNECTOR 2 */}
                <FlowConnector
                    active={detailsStage.status === 'active' || saveStage.status === 'active'}
                />

                {/* SAVE NODE */}
                <FlowNode
                    title="Save"
                    subtext={getSaveStatus()}
                    count={stats.jobs_saved}
                    active={saveStage.status === 'active'}
                    complete={saveStage.status === 'complete'}
                    icon={<Database className="w-6 h-6" />}
                    color="text-emerald-400"
                    borderColor="border-emerald-500/50"
                />
            </div>
        </div>
    )
}

function FlowNode({
    title,
    subtext,
    count,
    active,
    complete,
    icon,
    color,
    borderColor,
    queueCount
}: {
    title: string
    subtext: string
    count: number
    active: boolean
    complete?: boolean
    icon: React.ReactNode
    color: string
    borderColor: string
    queueCount?: number
}) {
    return (
        <div className={cn(
            "relative group flex flex-col items-center gap-3 transition-all duration-300",
            active ? "scale-105" : complete ? "opacity-90" : "opacity-70 grayscale-[0.3]"
        )}>
            {/* Node Circle/Card */}
            <div className={cn(
                "w-20 h-20 rounded-2xl flex items-center justify-center glass-card border-2 relative",
                borderColor,
                active ? "animate-pulse-glow shadow-[0_0_20px_rgba(var(--primary),0.3)]" : "border-white/10",
                complete && "border-emerald-500/50"
            )}>
                {/* Inner Glow */}
                {active && <div className="absolute inset-0 bg-white/5 rounded-2xl animate-pulse" />}

                {/* Icon */}
                <div className={cn(
                    "relative z-10 transition-transform duration-500",
                    active && "animate-float",
                    color,
                    complete && "text-emerald-400"
                )}>
                    {active ? (
                        <Loader2 className="w-6 h-6 animate-spin" />
                    ) : (
                        icon
                    )}
                </div>

                {/* Count Badge */}
                <div className={cn(
                    "absolute -top-3 -right-3 text-xs font-bold px-2 py-1 rounded-full border shadow-lg min-w-[1.5rem] text-center",
                    complete
                        ? "bg-emerald-500/20 text-emerald-400 border-emerald-500/30"
                        : "bg-secondary text-secondary-foreground border-white/10"
                )}>
                    {count}
                </div>

                {/* Queue Badge (for Details stage) */}
                {queueCount !== undefined && queueCount > 0 && (
                    <div className="absolute -bottom-2 -right-2 bg-yellow-500/20 text-yellow-400 border-yellow-500/30 text-[10px] font-bold px-1.5 py-0.5 rounded-full border animate-pulse">
                        +{queueCount}
                    </div>
                )}
            </div>

            {/* Label */}
            <div className="text-center space-y-1 max-w-[120px]">
                <h3 className={cn(
                    "font-bold text-sm tracking-wide uppercase",
                    color,
                    complete && "text-emerald-400"
                )}>
                    {title}
                </h3>
                <p className={cn(
                    "text-[11px] text-muted-foreground font-mono leading-tight",
                    active && "text-primary"
                )}>
                    {subtext}
                </p>
            </div>
        </div>
    )
}

function FlowConnector({ active, itemsInTransit }: { active: boolean; itemsInTransit?: number }) {
    return (
        <div className="flex-1 h-1 mx-4 relative bg-white/5 rounded-full overflow-hidden">
            {/* Base Line */}
            <div className="absolute inset-0 w-full h-full bg-white/5" />

            {/* Active Particle Flow */}
            {active && (
                <div className="absolute inset-0 w-full h-full">
                    <div className="absolute inset-0 bg-gradient-to-r from-transparent via-primary to-transparent opacity-80 w-1/2 animate-[flow_1s_linear_infinite]" />
                </div>
            )}

            {/* Items in transit indicator */}
            {itemsInTransit !== undefined && itemsInTransit > 0 && (
                <div className="absolute -top-5 left-1/2 -translate-x-1/2 text-[10px] text-yellow-400 font-mono animate-pulse">
                    {itemsInTransit} pending
                </div>
            )}
        </div>
    )
}
