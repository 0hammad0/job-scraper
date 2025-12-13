"use client"

import { ReactNode } from "react"
import { cn } from "@/lib/utils"
import { useScraperStore } from "@/stores/scraper-store"

interface MainContentProps {
  children: ReactNode
}

export function MainContent({ children }: MainContentProps) {
  const { sidebarOpen } = useScraperStore()

  return (
    <main
      className={cn(
        "flex-1 overflow-auto transition-all duration-300",
        sidebarOpen ? "lg:ml-0" : "lg:ml-0"
      )}
    >
      <div className="container mx-auto p-4 lg:p-6">{children}</div>
    </main>
  )
}
