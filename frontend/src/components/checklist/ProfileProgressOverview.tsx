import React from 'react';
import { Activity, FileText, Github, User, Users, type LucideIcon } from 'lucide-react';
import type { ChecklistAssignmentItem } from '@/services/api';
import { computeCategoryProgress, PROFILE_CATEGORIES } from '@/lib/checklistProgress';

interface ProfileProgressOverviewProps {
  items: ChecklistAssignmentItem[];
  selectedCategory?: string | null;
  onSelectCategory?: (categoryTitle: string | null) => void;
}

const CATEGORY_META: Record<
  string,
  {
    icon: LucideIcon;
    accentBar: string;
    iconBg: string;
    iconColor: string;
  }
> = {
  resume: {
    icon: User,
    accentBar: 'bg-blue-500',
    iconBg: 'bg-blue-50',
    iconColor: 'text-blue-600',
  },
  linkedin: {
    icon: Users,
    accentBar: 'bg-sky-600',
    iconBg: 'bg-sky-50',
    iconColor: 'text-sky-600',
  },
  github: {
    icon: Github,
    accentBar: 'bg-slate-800',
    iconBg: 'bg-slate-100',
    iconColor: 'text-slate-800',
  },
  digital: {
    icon: FileText,
    accentBar: 'bg-purple-500',
    iconBg: 'bg-purple-50',
    iconColor: 'text-purple-600',
  },
};

export function ProfileProgressOverview({
  items,
  selectedCategory,
  onSelectCategory,
}: ProfileProgressOverviewProps) {
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-[#0f172a] flex items-center gap-2">
          <Activity size={18} className="text-[#255e46]" />
          Progress Overview
        </h2>
        {selectedCategory && onSelectCategory && (
          <button
            type="button"
            onClick={() => onSelectCategory(null)}
            className="text-xs font-semibold text-[#0056d2] hover:underline"
          >
            Show All Categories
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {PROFILE_CATEGORIES.map((cat) => {
          const stats = computeCategoryProgress(items, cat.title);
          const meta = CATEGORY_META[cat.id] || CATEGORY_META.resume;
          const IconComponent = meta.icon;
          const isSelected = selectedCategory === cat.title;

          return (
            <div
              key={cat.id}
              onClick={() =>
                onSelectCategory &&
                onSelectCategory(isSelected ? null : cat.title)
              }
              className={`relative overflow-hidden rounded-2xl bg-white border p-4 transition-all ${
                onSelectCategory ? 'cursor-pointer hover:shadow-md' : ''
              } ${
                isSelected
                  ? 'border-[#0056d2] ring-2 ring-[#0056d2]/15'
                  : 'border-[#e2e8f0]'
              }`}
            >
              <div className={`absolute top-0 left-0 right-0 h-1 ${meta.accentBar}`} />

              <div className="flex items-start justify-between gap-2 pb-3 pt-1">
                <div className="flex items-center gap-2">
                  <div className={`p-2 rounded-lg ${meta.iconBg}`}>
                    <IconComponent size={15} className={meta.iconColor} />
                  </div>
                  <span className="text-xs font-semibold text-[#475569]">
                    {cat.title}
                  </span>
                </div>

                <div className="text-right shrink-0">
                  <div className="text-xl font-bold text-[#0f172a] leading-none">
                    {stats.percentage}%
                  </div>
                  <div className="text-[11px] text-[#64748b] mt-1">
                    {stats.completed}/{stats.total} tasks
                  </div>
                </div>
              </div>

              <div className="space-y-2">
                <div className="h-2 w-full bg-[#e2e8f0] rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${meta.accentBar}`}
                    style={{ width: `${stats.percentage}%` }}
                  />
                </div>
                <p className="text-[11px] text-[#64748b]">{cat.description}</p>
              </div>

              <div className="mt-3 flex items-center justify-between text-[11px]">
                <span className="text-[#64748b]">Status:</span>
                <span
                  className={`px-2 py-0.5 rounded-full font-semibold ${
                    stats.percentage >= 100
                      ? 'bg-emerald-100 text-emerald-800'
                      : stats.percentage >= 50
                      ? 'bg-amber-100 text-amber-800'
                      : 'bg-slate-100 text-slate-700'
                  }`}
                >
                  {stats.statusLabel}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
