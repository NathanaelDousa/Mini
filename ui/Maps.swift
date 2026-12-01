// Apple Maps for HOMEBASE: travel time with live traffic, and places nearby. Free, no API key.
// Built automatically by homebase/maps.py the first time it's needed. Prints one line of JSON.
//
//   homebase-maps eta  "<from>" "<to>"        -> {"minutes": 22, "usual": 17, "km": 19.4, "via": "A10"}
//     usual = the same trip at 3 AM (empty roads), so minutes - usual = the delay from traffic
//   homebase-maps near "<what>" "<around>"    -> [{"name": "Albert Heijn", "km": 0.4, "address": "…"}, …]
//   homebase-maps where "<address>"           -> {"lat": 52.37, "lon": 4.89}
//   homebase-maps suggest "<typed>" "<near>"  -> ["Damrak 1, 1012 LG Amsterdam", …]  (as you type an address;
//                                                <near> may be "": another address to rank results close to it)

import MapKit

func find(_ query: String, near region: MKCoordinateRegion? = nil) async throws -> [MKMapItem] {
    let request = MKLocalSearch.Request()
    request.naturalLanguageQuery = query
    if let region = region {
        request.region = region
        request.resultTypes = .pointOfInterest
        if #available(macOS 15, *) { request.regionPriority = .required }   // otherwise it's only a hint
    }
    return try await MKLocalSearch(request: request).start().mapItems
}

func place(_ query: String) async throws -> MKMapItem {
    guard let item = try await find(query).first else { throw Failure("can't find \(query)") }
    return item
}

// Apple's type-ahead for addresses (what Maps shows while you type).
@MainActor final class Suggest: NSObject, MKLocalSearchCompleterDelegate {
    let completer = MKLocalSearchCompleter()
    var done: CheckedContinuation<[String], Error>?
    func run(_ typed: String, near: MKCoordinateRegion?) async throws -> [String] {
        try await withCheckedThrowingContinuation { c in
            done = c
            completer.delegate = self
            completer.resultTypes = [.address, .pointOfInterest]
            if let near = near { completer.region = near }
            completer.queryFragment = typed
        }
    }
    nonisolated func completerDidUpdateResults(_ completer: MKLocalSearchCompleter) {
        MainActor.assumeIsolated { finish(completer) }
    }
    func finish(_ completer: MKLocalSearchCompleter) {
        done?.resume(returning: completer.results.prefix(6).map { r in
            r.subtitle.isEmpty || r.subtitle == "Search Nearby" ? r.title : "\(r.title), \(r.subtitle)" })
        done = nil
    }
    nonisolated func completer(_ completer: MKLocalSearchCompleter, didFailWithError error: Error) {
        MainActor.assumeIsolated { done?.resume(throwing: error); done = nil }
    }
}

struct Failure: Error { let text: String; init(_ text: String) { self.text = text } }

func run(_ args: [String]) async throws -> Any {
    guard args.count >= 2 else { throw Failure("usage: eta <from> <to> | near <what> <around> | where <address> | suggest <typed> <near>") }
    if args[0] == "eta" {
        let from = try await place(args[1]), to = try await place(args[2])
        func request(leaving: Date) -> MKDirections.Request {
            let r = MKDirections.Request()
            r.source = from; r.destination = to; r.transportType = .automobile
            r.departureDate = leaving                  // Apple includes the traffic expected then
            return r
        }
        let night: Date = {                            // a weekday night, like a normal commute
            let n = Calendar.current.nextDate(after: Date(), matching: DateComponents(hour: 3), matchingPolicy: .nextTime)!
            return Calendar.current.isDateInWeekend(n)
                ? Calendar.current.nextWeekend(startingAfter: n)!.end.addingTimeInterval(3 * 3600) : n
        }()
        async let now = MKDirections(request: request(leaving: Date())).calculateETA()
        async let usual = MKDirections(request: request(leaving: night)).calculateETA()
        async let route = MKDirections(request: request(leaving: Date())).calculate()
        let (n, u) = try await (now, usual)
        let via = (try? await route)?.routes.first?.name ?? ""
        return ["minutes": Int((n.expectedTravelTime / 60).rounded()), "usual": Int((u.expectedTravelTime / 60).rounded()),
                "km": (n.distance / 100).rounded() / 10, "via": via]
    }
    if args[0] == "near" {
        let center = try await place(args[2]).placemark.coordinate
        let here = CLLocation(latitude: center.latitude, longitude: center.longitude)
        let items = try await find(args[1], near: MKCoordinateRegion(center: center, latitudinalMeters: 5000, longitudinalMeters: 5000))
        return items.map { item -> [String: Any] in
            let c = item.placemark.coordinate
            let km = here.distance(from: CLLocation(latitude: c.latitude, longitude: c.longitude)) / 1000
            let street = [item.placemark.thoroughfare, item.placemark.subThoroughfare].compactMap { $0 }.joined(separator: " ")
            return ["name": item.name ?? args[1], "km": (km * 10).rounded() / 10, "address": street]
        }
        .filter { ($0["km"] as! Double) <= 10 }      // "nearest" means nearby
        .sorted { ($0["km"] as! Double) < ($1["km"] as! Double) }
        .prefix(3).map { $0 }
    }
    if args[0] == "where" {
        let c = try await place(args[1]).placemark.coordinate
        return ["lat": c.latitude, "lon": c.longitude]
    }
    if args[0] == "suggest" {
        var near: MKCoordinateRegion? = nil
        if !args[2].isEmpty, let c = try? await place(args[2]).placemark.coordinate {
            near = MKCoordinateRegion(center: c, latitudinalMeters: 50_000, longitudinalMeters: 50_000)
        }
        return try await Suggest().run(args[1], near: near)
    }
    throw Failure("unknown command \(args[0])")
}

var output: Any = ["error": "timed out"]
var finished = false
Task { @MainActor in
    do { output = try await run(Array(CommandLine.arguments.dropFirst())) }
    catch let e as Failure { output = ["error": e.text] }
    catch { output = ["error": error.localizedDescription] }
    finished = true
}
// MapKit answers on the main thread, so keep it running (a plain wait would block it forever).
let stop = Date() + 15
while !finished && Date() < stop { RunLoop.main.run(until: Date() + 0.1) }
let data = try! JSONSerialization.data(withJSONObject: output)
print(String(data: data, encoding: .utf8)!)
exit((output as? [String: Any])?["error"] == nil ? 0 : 1)
