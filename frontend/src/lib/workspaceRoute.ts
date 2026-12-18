/** Mandatory multi-business flowchart routing (pure, unit-tested):
 *  0 businesses -> create-business onboarding
 *  1 business   -> auto-select it, open its dashboard
 *  multiple     -> workspace selection screen
 */
export function workspaceRoute(membershipCount: number): string {
  if (membershipCount <= 0) return "/onboarding/create-business";
  if (membershipCount === 1) return "/app";
  return "/select-workspace";
}
