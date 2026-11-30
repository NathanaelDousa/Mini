// Apple Maps for HOMEBASE: travel time with live traffic, and places nearby. Free, no API key.
// Built automatically by homebase/maps.py the first time it's needed. Prints one line of JSON.
//
//   homebase-maps eta  "<from>" "<to>"        -> {"minutes": 22, "km": 19.4}
//   homebase-maps near "<what>" "<around>"    -> [{"name": "Albert Heijn", "km": 0.4, "address": "…"}, …]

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

struct Failure: Error { let text: String; init(_ text: String) { self.text = text } }

func run(_ args: [String]) async throws -> Any {
    guard args.count == 3 else { throw Failure("usage: eta <from> <to> | near <what> <around>") }
    if args[0] == "eta" {
        let request = MKDirections.Request()
        request.source = try await place(args[1])
        request.destination = try await place(args[2])
        request.transportType = .automobile
        request.departureDate = Date()                 // "now": Apple includes current traffic
        let eta = try await MKDirections(request: request).calculateETA()
        return ["minutes": Int((eta.expectedTravelTime / 60).rounded()), "km": (eta.distance / 100).rounded() / 10]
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
    throw Failure("unknown command \(args[0])")
}

var output: Any = ["error": "timed out"]
var finished = false
Task {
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
