/**
 * Published CMS files (documents such as PDF, and images) with the address of their public delivery record.
 * A marketer sees no public link on a document in the CMS; the components cmsFileLinks (tab page) and cmsFileLinkCard (the
 * open document, in the content editor) read the file link from jsonUrl in the browser (public JSON on the CDN).
 * Only typed fields are used: contentBody comes back as an opaque map that Apex cannot read or serialize.
 */
public with sharing class CmsFileLinks {

    public class Doc implements Comparable {
        @AuraEnabled public String id;
        @AuraEnabled public String contentKey;
        @AuraEnabled public String title;
        @AuraEnabled public String contentType;
        @AuraEnabled public String workspace;
        @AuraEnabled public Datetime publishedDate;
        @AuraEnabled public String jsonUrl;

        public Integer compareTo(Object other) {
            Datetime a = publishedDate, b = ((Doc) other).publishedDate;
            if (a == b) { return 0; }
            if (a == null) { return 1; }
            if (b == null) { return -1; }
            return a > b ? -1 : 1;
        }
    }

    /** The file types worth linking: documents (PDF and other files) and images. */
    private static final List<String> TYPES = new List<String>{ 'sfdc_cms__document', 'sfdc_cms__image' };

    public interface Source {
        List<Doc> fetch();
    }

    @TestVisible
    private static Source source = new ConnectSource();

    @AuraEnabled
    public static List<Doc> listDocuments() {
        List<Doc> out = new List<Doc>();
        Set<String> seen = new Set<String>();
        if (source == null) { return out; }
        for (Doc d : source.fetch()) {
            if (String.isBlank(d.jsonUrl) || seen.contains(d.id)) { continue; }
            seen.add(d.id);
            out.add(d);
        }
        out.sort();
        return out;
    }

    /**
     * One published document by ManagedContent Id (15 or 18 characters) or by content key; null when the item is not
     * published (the delivery channel holds published items only). Used by cmsFileLinkCard in the CMS content editor.
     */
    @AuraEnabled
    public static Doc getDocument(String idOrKey) {
        if (String.isBlank(idOrKey)) { return null; }
        String wanted = idOrKey.trim();
        for (Doc d : listDocuments()) {
            if (wanted.equals(d.contentKey) || sameId(d.id, wanted)) { return d; }
        }
        return null;
    }

    // Ids differ by case: String.equals is case-sensitive, == is not.
    private static Boolean sameId(String a, String b) {
        if (a == null || a.length() < 15 || b.length() < 15) { return false; }
        return a.left(15).equals(b.left(15));
    }

    /**
     * Delivery API of the public (CDN) channels: the channel type the marketing workspaces publish messages to.
     * One such channel serves every marketing workspace, so the list covers all of them.
     */
    public class ConnectSource implements Source {
        private final Integer pageSize = 100;
        private final Integer maxPages = 10;

        public List<Doc> fetch() {
            List<Doc> out = new List<Doc>();
            for (ManagedContentChannel ch : [SELECT Id FROM ManagedContentChannel WHERE Type = 'UserPermission']) {
                for (String contentType : TYPES) {
                    for (Integer page = 0; page < maxPages; page++) {
                        ConnectApi.ManagedContentDeliveryDocumentCollection c =
                            ConnectApi.ManagedContentDelivery.getManagedContentsForChannel(
                                ch.Id, null, null, contentType, null, null, null,
                                false, null, null, null, page, pageSize, true);
                        if (c == null || c.contents == null) { break; }
                        for (ConnectApi.AbstractManagedContentDeliveryDocument x : c.contents) {
                            Doc d = new Doc();
                            d.id = x.managedContentId;
                            d.contentKey = x.contentKey;
                            d.title = x.title;
                            d.contentType = contentType;
                            d.publishedDate = x.publishedDate;
                            d.jsonUrl = x.unauthenticatedUrl;
                            out.add(d);
                        }
                        if (c.contents.size() < pageSize) { break; }
                    }
                }
            }
            addWorkspaces(out);
            return out;
        }

        // The delivery API does not say which workspace an item lives in; the ManagedContent record does.
        private void addWorkspaces(List<Doc> docs) {
            Set<Id> ids = new Set<Id>();
            for (Doc d : docs) { ids.add((Id) d.id); }
            Map<Id, ManagedContent> found = new Map<Id, ManagedContent>(
                [SELECT Id, AuthoredManagedContentSpace.Name FROM ManagedContent WHERE Id IN :ids]);
            for (Doc d : docs) {
                ManagedContent mc = found.get((Id) d.id);
                d.workspace = mc == null ? null : mc.AuthoredManagedContentSpace.Name;
            }
        }
    }
}
