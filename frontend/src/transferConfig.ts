type TransferValues = Record<string, unknown>
type Api = (path:string, method?:string, body?:unknown) => Promise<any>

export function saveTransferChanges(api:Api, original:TransferValues, draft:TransferValues) {
  const changes:TransferValues = {}
  const expected:TransferValues = {}
  for (const [key,value] of Object.entries(draft)) {
    if (value === original[key]) continue
    changes[key] = value
    expected[key] = original[key]
  }
  return Object.keys(changes).length
    ? api('/transfer/config', 'PATCH', {changes,expected})
    : api('/transfer/config')
}
