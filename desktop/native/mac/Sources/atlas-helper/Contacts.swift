// The Mac's own Contacts, through the Contacts framework (CNContactStore), as Grok Bot's helper
// reads them: `contacts-find` finds people by name, number or email; `contacts-resolve` names the
// handles a text names (numbers and emails); `contacts-access` says whether macOS lets Atlas in,
// and with `request` shows macOS's prompt first. Nothing is written.
import Contacts
import Foundation

enum ContactsBook {
    static let store = CNContactStore()
    static let keys: [CNKeyDescriptor] = [
        CNContactGivenNameKey as CNKeyDescriptor,
        CNContactFamilyNameKey as CNKeyDescriptor,
        CNContactOrganizationNameKey as CNKeyDescriptor,
        CNContactPhoneNumbersKey as CNKeyDescriptor,
        CNContactEmailAddressesKey as CNKeyDescriptor,
    ]

    /// "granted", "denied", "restricted" or "not_asked"; with `request`, macOS's prompt first.
    static func access(request: Bool) -> [String: Any] {
        if request && CNContactStore.authorizationStatus(for: .contacts) == .notDetermined {
            let asked = DispatchSemaphore(value: 0)
            store.requestAccess(for: .contacts) { _, _ in asked.signal() }
            _ = asked.wait(timeout: .now() + 120)
        }
        return ["ok": true, "access": status()]
    }

    static func status() -> String {
        switch CNContactStore.authorizationStatus(for: .contacts) {
        case .authorized: return "granted"
        case .denied: return "denied"
        case .restricted: return "restricted"
        case .notDetermined: return "not_asked"
        @unknown default: return "granted"
        }
    }

    static func find(_ query: String, limit: Int) -> [String: Any] {
        guard status() == "granted" else { return failure("contacts_denied") }
        var found: [String: CNContact] = [:]
        var order: [String] = []
        for predicate in predicates(query) {
            let matched = (try? store.unifiedContacts(matching: predicate, keysToFetch: keys)) ?? []
            for contact in matched where found[contact.identifier] == nil {
                found[contact.identifier] = contact
                order.append(contact.identifier)
            }
        }
        let shown = order.prefix(limit).compactMap { found[$0] }.map(described)
        return ["ok": true, "contacts": shown, "total": order.count]
    }

    static func resolve(_ handles: [String]) -> [String: Any] {
        guard status() == "granted" else { return failure("contacts_denied") }
        var names: [String: String] = [:]
        for handle in handles.prefix(200) {
            let predicate = handle.contains("@")
                ? CNContact.predicateForContacts(matchingEmailAddress: handle)
                : CNContact.predicateForContacts(matching: CNPhoneNumber(stringValue: handle))
            let contact = (try? store.unifiedContacts(matching: predicate, keysToFetch: keys))?.first
            if let contact, let name = nameOf(contact) { names[handle] = name }
        }
        return ["ok": true, "names": names]
    }

    /// A name's words, a number and an email, each looked for; a query that is none of them finds
    /// by name alone.
    private static func predicates(_ query: String) -> [NSPredicate] {
        var all = [CNContact.predicateForContacts(matchingName: query)]
        if query.contains("@") {
            all.append(CNContact.predicateForContacts(matchingEmailAddress: query))
        }
        if query.filter(\.isNumber).count >= 7 {
            all.append(CNContact.predicateForContacts(matching: CNPhoneNumber(stringValue: query)))
        }
        return all
    }

    private static func described(_ contact: CNContact) -> [String: Any] {
        var shown: [String: Any] = [
            "name": nameOf(contact) ?? "",
            "phones": contact.phoneNumbers.map { phone -> [String: Any] in
                var each: [String: Any] = ["number": phone.value.stringValue]
                if let label = phone.label {
                    each["label"] = CNLabeledValue<CNPhoneNumber>.localizedString(forLabel: label)
                }
                return each
            },
            "emails": contact.emailAddresses.map { $0.value as String },
        ]
        if !contact.organizationName.isEmpty { shown["organization"] = contact.organizationName }
        return shown
    }

    private static func nameOf(_ contact: CNContact) -> String? {
        let name = [contact.givenName, contact.familyName].filter { !$0.isEmpty }.joined(separator: " ")
        if !name.isEmpty { return name }
        return contact.organizationName.isEmpty ? nil : contact.organizationName
    }
}
