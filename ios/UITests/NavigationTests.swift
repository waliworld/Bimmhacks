import XCTest

final class NavigationTests: XCTestCase {
    @MainActor
    func testOfflineNavigation() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()

        func tap(_ element: XCUIElement) {
            XCTAssertTrue(element.waitForExistence(timeout: 12), "Missing \(element)")
            element.tap()
        }
        func capture(_ name: String) {
            let image = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            image.name = name
            image.lifetime = .keepAlways
            add(image)
        }

        let tabs = app.tabBars.buttons
        XCTAssertTrue(tabs["Home"].waitForExistence(timeout: 25))
        XCTAssertTrue(tabs["Home"].isSelected)
        tap(app.buttons["home-reports"])
        XCTAssertTrue(app.buttons["Open JSON or TXT"].waitForExistence(timeout: 10))
        capture("Reports")
        tap(app.buttons["Try a sample comparison"])
        XCTAssertTrue(app.descendants(matching: .any)["sample-result"].waitForExistence(timeout: 10))
        capture("Sample")
        tap(app.segmentedControls.buttons["Partial"])
        XCTAssertTrue(app.descendants(matching: .any)["sample-incomplete"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.descendants(matching: .any)["sample-result"].exists)
        tap(app.buttons["Done"])
        tap(tabs["Backups"])
        XCTAssertTrue(app.buttons["Open backup JSON"].waitForExistence(timeout: 10))
        capture("Backups")
        tap(tabs["Vehicle"])
        XCTAssertTrue(app.buttons["Connection guide"].waitForExistence(timeout: 10))
        capture("Vehicle")
        tap(tabs["Home"])
        tap(app.buttons["home-backups"])
        XCTAssertTrue(app.buttons["Open backup JSON"].waitForExistence(timeout: 10))
        tap(tabs["Reports"])
        XCTAssertTrue(app.buttons["Open JSON or TXT"].waitForExistence(timeout: 10))
    }
}
