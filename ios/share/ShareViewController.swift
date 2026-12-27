import UIKit

final class ShareViewController: UIViewController {
    private let message = UILabel()
    private let action = UIButton(type: .system)
    private let cancel = UIButton(type: .system)
    private var saved = false

    private func local(_ english: String, _ hebrew: String) -> String {
        Locale.preferredLanguages.first?.hasPrefix("he") == true ? hebrew : english
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        preferredContentSize = CGSize(width: 360, height: 220)

        let title = UILabel()
        title.text = "HeOCR"
        title.font = .preferredFont(forTextStyle: .headline)
        title.adjustsFontForContentSizeCategory = true
        message.text = local("Save this document for offline reading.", "שמירת המסמך לקריאה ללא אינטרנט.")
        message.font = .preferredFont(forTextStyle: .body)
        message.adjustsFontForContentSizeCategory = true
        message.numberOfLines = 0
        action.setTitle(local("Save to HeOCR", "שמירה ל־HeOCR"), for: .normal)
        action.accessibilityIdentifier = "saveToHeOCR"
        action.addTarget(self, action: #selector(confirm), for: .touchUpInside)
        cancel.setTitle(local("Cancel", "ביטול"), for: .normal)
        cancel.addTarget(self, action: #selector(close), for: .touchUpInside)

        let panel = UIStackView(arrangedSubviews: [title, message, action, cancel])
        panel.axis = .vertical
        panel.spacing = 12
        panel.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(panel)
        NSLayoutConstraint.activate([
            panel.leadingAnchor.constraint(equalTo: view.layoutMarginsGuide.leadingAnchor),
            panel.trailingAnchor.constraint(equalTo: view.layoutMarginsGuide.trailingAnchor),
            panel.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 16),
        ])
    }

    @objc private func confirm() {
        if saved {
            extensionContext?.completeRequest(returningItems: nil)
            return
        }
        guard let items = extensionContext?.inputItems as? [NSExtensionItem],
              items.count == 1, let attachments = items[0].attachments, attachments.count == 1,
              let group = Bundle.main.object(forInfoDictionaryKey: "HeOCRShareGroup") as? String,
              let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) else {
            showError()
            return
        }
        action.isEnabled = false
        cancel.isEnabled = false
        let inbox = container.appendingPathComponent("Shared Documents", isDirectory: true)
        ShareInbox.save(attachments[0], to: inbox) { [weak self] result in
            DispatchQueue.main.async {
                guard let self else { return }
                self.cancel.isEnabled = true
                switch result {
                case .success:
                    self.saved = true
                    self.message.text = self.local("Saved. Open HeOCR to read the document.", "נשמר. אפשר לפתוח את HeOCR כדי לקרוא את המסמך.")
                    self.action.setTitle(self.local("Done", "סיום"), for: .normal)
                    self.action.isEnabled = true
                    self.cancel.isHidden = true
                case .failure:
                    self.showError()
                }
            }
        }
    }

    private func showError() {
        message.text = local("Couldn’t save this file. Choose a PDF, a Word, Excel or PowerPoint file, a saved web page or an image, up to 200 MB.",
                             "לא הצלחנו לשמור את הקובץ. בחרו תמונה, קובץ PDF,‏ Word,‏ Excel או PowerPoint, או דף אינטרנט שמור, בגודל של עד 200 מגה־בייט.")
        action.isEnabled = false
        cancel.isEnabled = true
    }

    @objc private func close() {
        extensionContext?.cancelRequest(withError: NSError(domain: NSCocoaErrorDomain, code: NSUserCancelledError))
    }
}
