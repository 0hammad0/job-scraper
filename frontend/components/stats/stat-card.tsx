"use client"

import { LucideIcon } from "lucide-react"
import { Card, CardContent } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import { cn } from "@/lib/utils"

interface StatCardProps {
  title: string
  value: number
  icon: LucideIcon
  color: "blue" | "green" | "red" | "yellow"
  progress?: number
  percentage?: number
}

const colorClasses = {
  blue: {
    icon: "text-blue-500",
    progress: "bg-blue-500",
    badge: "bg-blue-500/10 text-blue-500",
  },
  green: {
    icon: "text-green-500",
    progress: "bg-green-500",
    badge: "bg-green-500/10 text-green-500",
  },
  red: {
    icon: "text-red-500",
    progress: "bg-red-500",
    badge: "bg-red-500/10 text-red-500",
  },
  yellow: {
    icon: "text-yellow-500",
    progress: "bg-yellow-500",
    badge: "bg-yellow-500/10 text-yellow-500",
  },
}

export function StatCard({
  title,
  value,
  icon: Icon,
  color,
  progress,
  percentage,
}: StatCardProps) {
  const colors = colorClasses[color]

  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Icon className={cn("h-4 w-4", colors.icon)} />
            <span className="text-sm text-muted-foreground">{title}</span>
          </div>
          {percentage !== undefined && (
            <Badge variant="outline" className={cn("text-xs", colors.badge)}>
              {percentage}%
            </Badge>
          )}
        </div>

        <div className="mt-2">
          <p className={cn("text-2xl font-bold", value > 0 && "animate-pop-in")}>
            {value.toLocaleString()}
          </p>
        </div>

        {progress !== undefined && (
          <Progress
            value={progress}
            className="mt-2 h-1"
            indicatorClassName={colors.progress}
          />
        )}
      </CardContent>
    </Card>
  )
}
