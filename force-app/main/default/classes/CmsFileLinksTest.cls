@IsTest
private class CmsFileLinksTest {

    private class StubSource implements CmsFileLinks.Source {
        public List<CmsFileLinks.Doc> fetch() {
            return new List<CmsFileLinks.Doc>{
                doc('A', 'Older', Datetime.newInstanceGmt(2026, 1, 1), 'https://cdn.example.com/a'),
                doc('B', 'No link', Datetime.newInstanceGmt(2026, 3, 1), null),
                doc('C', 'Newer', Datetime.newInstanceGmt(2026, 2, 1), 'https://cdn.example.com/c'),
                doc('C', 'Newer (same item from a second channel)', Datetime.newInstanceGmt(2026, 2, 1), 'https://cdn.example.com/c2')
            };
        }
    }

    private static CmsFileLinks.Doc doc(String id, String title, Datetime published, String jsonUrl) {
        CmsFileLinks.Doc d = new CmsFileLinks.Doc();
        d.id = id;
        d.contentKey = 'KEY' + id;
        d.title = title;
        d.publishedDate = published;
        d.jsonUrl = jsonUrl;
        d.workspace = 'Workspace ' + id;
        return d;
    }

    @IsTest
    static void listsOnlyLinkableDocumentsNewestFirstWithoutDuplicates() {
        CmsFileLinks.source = new StubSource();
        List<CmsFileLinks.Doc> docs = CmsFileLinks.listDocuments();
        Assert.areEqual(2, docs.size(), 'the item without a link and the duplicate are dropped');
        Assert.areEqual('Newer', docs[0].title);
        Assert.areEqual('Older', docs[1].title);
        Assert.areEqual('https://cdn.example.com/c', docs[0].jsonUrl);
        Assert.areEqual('Workspace C', docs[0].workspace, 'the workspace name travels with the document');
    }

    private class EmptySource implements CmsFileLinks.Source {
        public List<CmsFileLinks.Doc> fetch() {
            return new List<CmsFileLinks.Doc>();
        }
    }

    private class InternalException extends Exception {}

    private class FailingSource implements CmsFileLinks.Source {
        public List<CmsFileLinks.Doc> fetch() {
            throw new InternalException('internal detail 0apxx');
        }
    }

    @IsTest
    static void emptySourceGivesEmptyList() {
        CmsFileLinks.source = new EmptySource();
        Assert.areEqual(0, CmsFileLinks.listDocuments().size());
        Assert.isNull(CmsFileLinks.getDocument('KEYANY'));
    }

    @IsTest
    static void failureReachesTheBrowserAsAPlainMessage() {
        CmsFileLinks.source = new FailingSource();
        for (Integer i = 0; i < 2; i++) {
            try {
                if (i == 0) {
                    CmsFileLinks.listDocuments();
                } else {
                    CmsFileLinks.getDocument('KEYANY');
                }
                Assert.fail('a failing source must raise an error the component can show');
            } catch (AuraHandledException e) {
                Assert.areEqual(CmsFileLinks.READ_FAILED, e.getMessage(), 'a plain message, no internal detail');
            }
        }
    }

    @IsTest
    static void findsOneDocumentByIdInEitherLengthOrByContentKey() {
        CmsFileLinks.source = new LongIdSource();
        Assert.areEqual('Rules', CmsFileLinks.getDocument('a0X000000000001AAA').title, '18-character Id');
        Assert.areEqual('Rules', CmsFileLinks.getDocument('a0X000000000001').title, '15-character Id');
        Assert.areEqual('Rules', CmsFileLinks.getDocument('KEYRULES').title, 'content key');
        Assert.areEqual('https://cdn.example.com/r', CmsFileLinks.getDocument('KEYRULES').jsonUrl);
    }

    @IsTest
    static void unpublishedOrUnknownDocumentGivesNull() {
        CmsFileLinks.source = new LongIdSource();
        Assert.isNull(CmsFileLinks.getDocument('a0X000000000009AAA'), 'not in the delivery channel: not published');
        Assert.isNull(CmsFileLinks.getDocument('KEYDRAFT'), 'no delivery record address');
        Assert.isNull(CmsFileLinks.getDocument(''));
        Assert.isNull(CmsFileLinks.getDocument(null));
    }

    private class LongIdSource implements CmsFileLinks.Source {
        public List<CmsFileLinks.Doc> fetch() {
            CmsFileLinks.Doc rules = doc('a0X000000000001AAA', 'Rules', Datetime.newInstanceGmt(2026, 1, 1), 'https://cdn.example.com/r');
            rules.contentKey = 'KEYRULES';
            CmsFileLinks.Doc draft = doc('a0X000000000002AAA', 'Draft', Datetime.newInstanceGmt(2026, 1, 2), null);
            draft.contentKey = 'KEYDRAFT';
            return new List<CmsFileLinks.Doc>{ rules, draft };
        }
    }

    // ConnectApi needs real org data: this only proves that the delivery call compiles and runs in the org.
    @IsTest(SeeAllData=true)
    static void connectSourceRunsAgainstTheOrg() {
        List<CmsFileLinks.Doc> docs = new CmsFileLinks.ConnectSource().fetch();
        Assert.isNotNull(docs);
        for (CmsFileLinks.Doc d : docs) {
            Assert.isTrue(String.isNotBlank(d.id) && String.isNotBlank(d.title), 'id and title are filled');
            Assert.isTrue(String.isNotBlank(d.workspace), 'workspace name is filled for ' + d.title);
            Assert.isTrue(d.contentType == 'sfdc_cms__document' || d.contentType == 'sfdc_cms__image', 'documents and images only: ' + d.contentType);
        }
    }
}
