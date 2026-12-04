import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { AnalystWorkspace } from "../analyst/AnalystWorkspace";
import { api, type S } from "../api/client";
import { PageHeader } from "../components/ui";

export function AnalystPage() {
  const [sp] = useSearchParams();
  const ocid = sp.get("tender");
  const org = sp.get("org");
  const tender = useQuery({ queryKey: ["tender", ocid, ""], enabled: !!ocid, queryFn: () => api.get<S["TenderDetail"]>(`/tenders/${ocid}`) });
  const company = useQuery({ queryKey: ["org", org], enabled: !!org, queryFn: () => api.get<S["OrganizationDetail"]>(`/organizations/${encodeURIComponent(org!)}`) });
  return (
    <div className="flex h-[calc(100dvh-3rem)] min-h-[640px] flex-col">
      <PageHeader title="AI procurement analyst"
        actions={(ocid || org) && <Link className="btn" to="/analyst">Clear context</Link>}>
        {ocid ? <>Context: tender <Link className="link" to={`/tenders/${ocid}`}>{tender.data?.title ?? ocid}</Link></>
          : org ? <>Context: company <Link className="link" to={`/companies/${encodeURIComponent(org)}`}>{company.data?.name ?? org}</Link></>
          : "Answers come from the procurement graph, with every figure linked to the records behind it."}
      </PageHeader>
      <div className="panel min-h-0 flex-1 overflow-hidden">
        <AnalystWorkspace tenderOcid={ocid} organizationId={org} />
      </div>
    </div>
  );
}
