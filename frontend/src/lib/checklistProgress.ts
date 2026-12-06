import type { ChecklistAssignmentItem } from '@/services/api';

export interface ProfileCategoryConfig {
  id: string;
  title: string;
  description: string;
}

export const PROFILE_CATEGORIES: ProfileCategoryConfig[] = [
  {
    id: 'resume',
    title: 'Resume Profile',
    description: 'Build your professional resume',
  },
  {
    id: 'linkedin',
    title: 'LinkedIn Profile',
    description: 'Optimize your LinkedIn presence',
  },
  {
    id: 'github',
    title: 'GitHub Profile',
    description: 'Showcase your coding projects',
  },
  {
    id: 'digital',
    title: 'Digital Portfolio',
    description: 'Complete your online presence',
  },
];

export function toCategorySlug(value: string | undefined | null): string {
  return (value || '').trim().toLowerCase().replace(/\s+/g, '_');
}

export function categoryMatches(itemCategory: string | undefined | null, targetCategory: string): boolean {
  const slugA = toCategorySlug(itemCategory);
  const slugB = toCategorySlug(targetCategory);
  if (slugA === slugB) return true;
  const keyword = targetCategory.split(' ')[0].toLowerCase();
  return slugA.includes(keyword);
}

export function parseChecklistSteps(raw: unknown): string[] {
  if (!raw) return [];
  if (typeof raw === 'string') {
    const trimmed = raw.trim();
    if (!trimmed) return [];
    if (trimmed.startsWith('[') || trimmed.startsWith('{')) {
      try {
        return parseChecklistSteps(JSON.parse(trimmed));
      } catch {
        // fall through to text split
      }
    }
    return trimmed
      .split(/\n|•/)
      .map((s) => s.replace(/^[-*\d.\s]+/, '').trim())
      .filter(Boolean);
  }
  if (Array.isArray(raw)) {
    return raw.map((s) => String(s).trim()).filter(Boolean);
  }
  if (typeof raw === 'object' && raw !== null && Array.isArray((raw as { steps?: unknown }).steps)) {
    return ((raw as { steps: unknown[] }).steps).map((s) => String(s).trim()).filter(Boolean);
  }
  return [];
}

export function isChecklistTaskComplete(status: string | undefined | null): boolean {
  return status === 'verified' || status === 'submitted';
}

export function canSubmitChecklist(steps: string[], checkedSteps: Record<number, boolean>): boolean {
  return steps.length > 0 && steps.every((_, index) => checkedSteps[index] === true);
}

export function getProgressStatusLabel(percentage: number): 'Complete' | 'In Progress' | 'Getting Started' {
  if (percentage >= 100) return 'Complete';
  if (percentage >= 50) return 'In Progress';
  return 'Getting Started';
}

export interface CategoryProgressSummary {
  total: number;
  completed: number;
  percentage: number;
  statusLabel: 'Complete' | 'In Progress' | 'Getting Started';
}

export function computeCategoryProgress(
  items: ChecklistAssignmentItem[],
  categoryTitle: string
): CategoryProgressSummary {
  const categoryItems = items.filter((item) => categoryMatches(item.category, categoryTitle));
  const total = categoryItems.length;
  const completed = categoryItems.filter((item) =>
    isChecklistTaskComplete(item.assignment?.status)
  ).length;
  const percentage = total === 0 ? 0 : Math.round((completed / total) * 100);
  return {
    total,
    completed,
    percentage,
    statusLabel: getProgressStatusLabel(percentage),
  };
}
