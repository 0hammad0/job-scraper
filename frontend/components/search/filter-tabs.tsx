"use client"

import { useScraperStore, useFilters } from "@/stores/scraper-store"
import type { WorkType, EmploymentType, PostedDate } from "@/lib/types"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Badge } from "@/components/ui/badge"
import { Checkbox } from "@/components/ui/checkbox"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { MapPin, Briefcase, DollarSign, Calendar } from "lucide-react"

const workTypes: { value: WorkType; label: string }[] = [
  { value: "any", label: "Any" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-Site" },
]

const employmentTypes: { value: EmploymentType; label: string }[] = [
  { value: "fulltime", label: "Full-time" },
  { value: "contract", label: "Contract" },
  { value: "parttime", label: "Part-time" },
  { value: "thirdparty", label: "Third Party" },
]

const postedDates: { value: PostedDate; label: string }[] = [
  { value: "any", label: "Any time" },
  { value: "24h", label: "Last 24 hours" },
  { value: "3d", label: "Last 3 days" },
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
]

const salaryPresets = [
  { label: "$50K+", value: 50000 },
  { label: "$100K+", value: 100000 },
  { label: "$150K+", value: 150000 },
  { label: "$200K+", value: 200000 },
]

export function FilterTabs() {
  const { setFilters } = useScraperStore()
  const { filters } = useFilters()

  const countActiveFilters = (tab: string): number => {
    switch (tab) {
      case "location":
        return (
          (filters.location ? 1 : 0) +
          (filters.radius !== 25 ? 1 : 0) +
          (filters.workType !== "any" ? 1 : 0)
        )
      case "jobtype":
        return filters.employmentTypes.length
      case "salary":
        return (filters.minSalary > 0 ? 1 : 0) + (filters.maxSalary > 0 ? 1 : 0)
      case "posted":
        return filters.postedDate !== "any" ? 1 : 0
      default:
        return 0
    }
  }

  const toggleEmploymentType = (type: EmploymentType) => {
    const current = filters.employmentTypes
    if (current.includes(type)) {
      setFilters({ employmentTypes: current.filter((t) => t !== type) })
    } else {
      setFilters({ employmentTypes: [...current, type] })
    }
  }

  return (
    <div className="space-y-2">
      <label className="text-sm font-medium">Filters</label>
      <Tabs defaultValue="location" className="w-full">
        <TabsList className="grid w-full grid-cols-4">
          <TabsTrigger value="location" className="relative text-xs">
            <MapPin className="mr-1 h-3 w-3" />
            <span className="hidden sm:inline">Location</span>
            {countActiveFilters("location") > 0 && (
              <Badge variant="default" className="absolute -right-1 -top-1 h-4 w-4 p-0 text-[10px]">
                {countActiveFilters("location")}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="jobtype" className="relative text-xs">
            <Briefcase className="mr-1 h-3 w-3" />
            <span className="hidden sm:inline">Type</span>
            {countActiveFilters("jobtype") > 0 && (
              <Badge variant="default" className="absolute -right-1 -top-1 h-4 w-4 p-0 text-[10px]">
                {countActiveFilters("jobtype")}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="salary" className="relative text-xs">
            <DollarSign className="mr-1 h-3 w-3" />
            <span className="hidden sm:inline">Salary</span>
            {countActiveFilters("salary") > 0 && (
              <Badge variant="default" className="absolute -right-1 -top-1 h-4 w-4 p-0 text-[10px]">
                {countActiveFilters("salary")}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="posted" className="relative text-xs">
            <Calendar className="mr-1 h-3 w-3" />
            <span className="hidden sm:inline">Posted</span>
            {countActiveFilters("posted") > 0 && (
              <Badge variant="default" className="absolute -right-1 -top-1 h-4 w-4 p-0 text-[10px]">
                {countActiveFilters("posted")}
              </Badge>
            )}
          </TabsTrigger>
        </TabsList>

        {/* Location Tab */}
        <TabsContent value="location" className="space-y-3 pt-2">
          <div className="space-y-1.5">
            <Label className="text-xs">City, State, or ZIP</Label>
            <Input
              placeholder="e.g., San Francisco, CA"
              value={filters.location}
              onChange={(e) => setFilters({ location: e.target.value })}
              className="h-8 text-sm"
            />
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs">Radius</Label>
            <Select
              value={String(filters.radius)}
              onValueChange={(v) => setFilters({ radius: parseInt(v) })}
            >
              <SelectTrigger className="h-8 text-sm">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="10">10 miles</SelectItem>
                <SelectItem value="25">25 miles</SelectItem>
                <SelectItem value="50">50 miles</SelectItem>
                <SelectItem value="100">100 miles</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs">Work Type</Label>
            <div className="flex flex-wrap gap-1.5">
              {workTypes.map((type) => (
                <Button
                  key={type.value}
                  variant={filters.workType === type.value ? "default" : "outline"}
                  size="sm"
                  className="h-7 text-xs"
                  onClick={() => setFilters({ workType: type.value })}
                >
                  {type.label}
                </Button>
              ))}
            </div>
          </div>
        </TabsContent>

        {/* Job Type Tab */}
        <TabsContent value="jobtype" className="space-y-3 pt-2">
          <Label className="text-xs">Employment Type</Label>
          <div className="space-y-2">
            {employmentTypes.map((type) => (
              <div key={type.value} className="flex items-center space-x-2">
                <Checkbox
                  id={type.value}
                  checked={filters.employmentTypes.includes(type.value)}
                  onCheckedChange={() => toggleEmploymentType(type.value)}
                />
                <label
                  htmlFor={type.value}
                  className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70"
                >
                  {type.label}
                </label>
              </div>
            ))}
          </div>
        </TabsContent>

        {/* Salary Tab */}
        <TabsContent value="salary" className="space-y-3 pt-2">
          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1.5">
              <Label className="text-xs">Min Salary</Label>
              <Input
                type="number"
                placeholder="0"
                value={filters.minSalary || ""}
                onChange={(e) =>
                  setFilters({ minSalary: parseInt(e.target.value) || 0 })
                }
                className="h-8 text-sm"
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Max Salary</Label>
              <Input
                type="number"
                placeholder="0"
                value={filters.maxSalary || ""}
                onChange={(e) =>
                  setFilters({ maxSalary: parseInt(e.target.value) || 0 })
                }
                className="h-8 text-sm"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs">Quick Presets</Label>
            <div className="flex flex-wrap gap-1.5">
              {salaryPresets.map((preset) => (
                <Button
                  key={preset.value}
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs"
                  onClick={() => setFilters({ minSalary: preset.value })}
                >
                  {preset.label}
                </Button>
              ))}
            </div>
          </div>
        </TabsContent>

        {/* Posted Date Tab */}
        <TabsContent value="posted" className="space-y-3 pt-2">
          <Label className="text-xs">Posted Within</Label>
          <div className="space-y-2">
            {postedDates.map((date) => (
              <div key={date.value} className="flex items-center space-x-2">
                <input
                  type="radio"
                  id={date.value}
                  name="postedDate"
                  checked={filters.postedDate === date.value}
                  onChange={() => setFilters({ postedDate: date.value })}
                  className="h-4 w-4 border-gray-300 text-primary focus:ring-primary"
                />
                <label htmlFor={date.value} className="text-sm">
                  {date.label}
                </label>
              </div>
            ))}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  )
}
