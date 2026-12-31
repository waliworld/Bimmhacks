# DME service options for BMW owners and workshops

**Bimmhacks cannot unlock a DME.** BMW documents factory programming, diagnostics and certain control unit replacement procedures. I found no public BMW interface, licensed third-party integration or vehicle list for unlocking an engine control unit in the sources below. No DME unlock price is established. A workshop should confirm the specific repair by VIN before anyone buys access.

The DME manages the engine. The MGU is the infotainment head unit. Restoring MGU coding or comparing fault codes provides no evidence about DME lock status. This tab does neither a lock check nor a vehicle write.

## Choosing a service

| Vehicle or operation | BMW service | Limits |
| --- | --- | --- |
| BMW F and G series and newer vehicles | ISTA diagnostics and factory programming | Check the individual control unit and supported measures in BMW's service system. |
| BMW E series and MINI R series | ISTA/P programming | BMW specifies unmodified vehicles and trained technicians. Some older vehicles need a hardware adapter. |
| Replacement control unit | ECU Validation where BMW requires it | The workshop must establish eligibility for that session. This does not authorize custom engine software. |
| Another series or market | Ask the local BMW service provider to check the VIN and production date | No coverage inferred from iDrive version, engine family or the OBD report. |

BMW's [TIS Site Features guide, sections 1 and 2](https://bmwtechinfo.bmwgroup.com/tisUI/assets/site_information.pdf) describes these applications. The table covers factory service only. There is no verified set of vehicles for a Bimmhacks DME unlock.

The [AOS Starter Guide](https://aos.bmwgroup.com/getting-started) also describes IRAP Next for technical support sessions requested by BMW, RITA for remote diagnostics and Connected RMI Services for customer-approved vehicle data and voice contacts. These services do not document a native DME unlock operation. ISTA programming requires the current ISTA Programming Client.

## Access and costs

| Region | Who can use the portal | Portal access prices observed on 27 December 2026 |
| --- | --- | --- |
| United States and Canada | Register with [BMW TIS](https://bmwtechinfo.bmwgroup.com/tisUI/). MINI and Rolls-Royce use separate accounts and subscriptions. | BMW TIS lists $32 for 24 hours, $270 for 30 days or $2,700 for a year. |
| Other markets where available | [BMW AOS](https://aos.bmwgroup.com/getting-started) verifies workshop registration. Its licence covers eligible independent operators in the EEA and Switzerland and others qualifying under comparable rules or with BMW approval. | [Electrical Diagnosis & Programming](https://aos.bmwgroup.com/price-list) lists €9 per hour, €19 per day, €99 per week, €340 per month or €3,305 per year. Free registration alone does not include programming. |

Check the live portal before paying. Prices are for time-limited access. Equipment, local taxes, parts, labour and any additional approvals may cost extra. Ask the workshop about authorization for security-related work, including SERMI where applicable. Do not share account credentials.

BMW's [technical requirements](https://aos.bmwgroup.com/technical-requirements) list a 64-bit Windows 10 or 11 Professional or Enterprise computer, a wired network, ICOM Next (recommended) or a compatible SAE J2534 pass-through device with drivers, and additional runtime and storage requirements. The Bimmhacks cable alone does not establish compatibility.

## Integration decision

The desktop tab shows regional fees, a vehicle-series guide and links to public BMW pages. It uses no paid libraries, uploads no VIN or report, and collects no credentials. Opening a link uses the system browser. All authorization stays with the provider.

BMW's [AOS conditions, sections 3–5](https://aos.bmwgroup.com/conditions-of-use) make the licence personal and non-transferable and prohibit automated extraction. A subscription does not grant redistribution rights. For a native integration, obtain a written provider agreement, supported operation and vehicle matrix, documented API and customer consent process, plus a test environment with verifiable outcomes. Until then, keep the feature informational.
