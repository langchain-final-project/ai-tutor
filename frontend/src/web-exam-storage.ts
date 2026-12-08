// Keep old, unowned answers intact; never assign them to a signed-in account implicitly.
export function webExamStorageId(id:string,userId?:string) {
  return userId ? `account:${encodeURIComponent(userId)}:${id}` : id;
}
